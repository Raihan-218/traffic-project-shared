"""REST and WebSocket API.

Module owner: Sheikh Raihan (API, Security, Backend)

    uvicorn backend.main:app --port 8000

Interactive documentation is served at /docs.
"""

import asyncio
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database import Database
from backend.models import AuditLog, EmergencyEvent, SignalEvent, TrafficCount, User
from backend.runtime import Runtime
from backend.security import (
    ROLES, LoginLimiter, check_password, create_token, read_token, same_key, sign,
)
from backend.settings import Settings, get_settings
from decision.density import PCU
from decision.network import load_network

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/login")


# ----- request bodies -----
class CountsIn(BaseModel):
    junction: str
    approach: str
    counts: dict[str, Annotated[int, Field(ge=0, le=500)]]
    passed: int = Field(0, ge=0, le=500)
    emergency: bool = False


class EmergencyIn(BaseModel):
    junction: str
    approach: str


class ControlIn(BaseModel):
    mode: Literal["adaptive", "fixed"] | None = None
    source: Literal["simulation", "camera"] | None = None


class AckIn(BaseModel):
    signals: dict[str, str]
    state: Literal["applied", "fallback"]


# ----- dependencies -----
def runtime(request: Request) -> Runtime:
    return request.app.state.runtime


def settings_of(request: Request) -> Settings:
    return request.app.state.settings


def database(request: Request):
    yield from request.app.state.database.session()


Live = Annotated[Runtime, Depends(runtime)]
Config = Annotated[Settings, Depends(settings_of)]
Db = Annotated[Session, Depends(database)]


def current_user(token: Annotated[str, Depends(oauth2)], config: Config, db: Db) -> User:
    username = read_token(token, config.jwt_secret)
    user = db.scalar(select(User).where(User.username == username)) if username else None
    if user is None:
        raise HTTPException(401, "Please log in again", {"WWW-Authenticate": "Bearer"})
    return user


def operator(user: Annotated[User, Depends(current_user)]) -> User:
    if ROLES[user.role] < ROLES["operator"]:
        raise HTTPException(403, "Operator role required")
    return user


def device(config: Config, x_device_key: Annotated[str | None, Header()] = None) -> None:
    if not same_key(x_device_key, config.device_key):
        raise HTTPException(401, "Invalid device key")


def known(live: Runtime, junction: str, approach: str | None = None) -> None:
    info = live.network.junctions.get(junction)
    if info is None:
        raise HTTPException(404, "Unknown junction")
    if approach is not None and approach not in info.approaches:
        raise HTTPException(404, "Unknown approach")


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        network = load_network()
        app.state.settings = config
        app.state.database = Database(config.database_url)
        app.state.database.create(network)
        app.state.runtime = Runtime(network, app.state.database, config)
        app.state.limiter = LoginLimiter()
        loop = asyncio.create_task(app.state.runtime.run()) if config.run_loop else None
        yield
        if loop:
            loop.cancel()
        app.state.runtime.flush()
        app.state.database.engine.dispose()

    app = FastAPI(title="Traffic Management for Urban Congestion", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=config.cors_origins,
                       allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])

    @app.get("/api/health")
    def health(live: Live):
        return {"ok": live.error is None, "uptime_s": live.seconds}

    # ----- people -----
    @app.post("/api/login")
    def login(request: Request, form: Annotated[OAuth2PasswordRequestForm, Depends()],
              config: Config, db: Db):
        address = request.client.host if request.client else "unknown"
        limiter: LoginLimiter = request.app.state.limiter
        if limiter.blocked(address):
            raise HTTPException(429, "Too many failed logins. Try again in 5 minutes.")
        user = db.scalar(select(User).where(User.username == form.username))
        if not check_password(form.password, user.password_hash if user else None):
            limiter.failed(address)
            raise HTTPException(401, "Wrong username or password")
        return {"access_token": create_token(user.username, config.jwt_secret, config.token_minutes),
                "token_type": "bearer", "username": user.username, "role": user.role}

    @app.get("/api/state")
    def state(live: Live, _: Annotated[User, Depends(current_user)]):
        return live.snapshot()

    @app.websocket("/api/live")
    async def live_updates(socket: WebSocket):
        """The first message must be the login token; it never appears in a URL."""
        await socket.accept()
        try:
            token = await asyncio.wait_for(socket.receive_text(), timeout=5)
            username = read_token(token, config.jwt_secret)
            if username is None:
                await socket.close(4401)
                return
            while read_token(token, config.jwt_secret):
                await socket.send_json(app.state.runtime.snapshot())
                await asyncio.sleep(1)
            await socket.close(4401)
        except asyncio.TimeoutError:
            await socket.close(4401)
        except (WebSocketDisconnect, RuntimeError):
            pass

    @app.post("/api/emergency")
    def emergency(body: EmergencyIn, live: Live, db: Db, user: Annotated[User, Depends(operator)]):
        known(live, body.junction, body.approach)
        source = f"operator {user.username}"
        if live.source[body.junction] == "simulation":
            accepted = live.add_simulated_ambulance(body.junction, body.approach, source)
        else:
            accepted = live.request_emergency(body.junction, body.approach, source)
        db.add(AuditLog(actor=user.username, action=(
            f"emergency {body.junction}/{body.approach} {'accepted' if accepted else 'refused'}")))
        db.commit()
        if not accepted:
            raise HTTPException(409, "Another priority is active, or this approach just had one")
        return {"accepted": True}

    @app.post("/api/junctions/{junction}/control")
    def control(junction: str, body: ControlIn, live: Live, db: Db,
                user: Annotated[User, Depends(operator)]):
        known(live, junction)
        if body.mode:
            live.coordinator.controllers[junction].set_mode(body.mode)
        if body.source:
            live.source[junction] = body.source
        db.add(AuditLog(actor=user.username, action=(
            f"{junction} mode={body.mode} source={body.source}")))
        db.commit()
        return live.snapshot()

    # ----- history -----
    @app.get("/api/history/{junction}")
    def history(junction: str, live: Live, db: Db, _: Annotated[User, Depends(current_user)],
                minutes: int = 60):
        """Density per approach over time, plus totals for the period."""
        known(live, junction)
        minutes = min(max(minutes, 5), 7 * 24 * 60)
        since = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        rows = db.scalars(select(TrafficCount).where(
            TrafficCount.junction_id == junction, TrafficCount.at >= since)
            .order_by(TrafficCount.at)).all()
        size = max(minutes * 60 / 120, 15)      # at most about 120 points per line
        buckets: dict[int, dict[str, list[float]]] = {}
        for row in rows:
            at = row.at if row.at.tzinfo else row.at.replace(tzinfo=timezone.utc)
            bucket = buckets.setdefault(int(at.timestamp() // size), {})
            bucket.setdefault(row.approach, []).append(row.density_pcu)
        greens = db.execute(
            select(SignalEvent.approach, func.count(), func.avg(SignalEvent.planned_green_s))
            .where(SignalEvent.junction_id == junction, SignalEvent.at >= since)
            .group_by(SignalEvent.approach)).all()
        by_green = {name: (count, average) for name, count, average in greens}
        passed: dict[str, int] = {}
        for row in rows:
            passed[row.approach] = passed.get(row.approach, 0) + row.passed
        return {
            "junction": junction, "minutes": minutes,
            "density": [{"at": key * size, "values": {
                a: round(sum(v) / len(v), 1) for a, v in values.items()}}
                for key, values in sorted(buckets.items())],
            "approaches": [{
                "name": a, "passed": passed.get(a, 0),
                "greens": by_green.get(a, (0, 0))[0],
                "average_planned_green_s": round(by_green.get(a, (0, 0))[1], 1),
            } for a in live.network.junctions[junction].approaches],
        }

    @app.get("/api/emergencies")
    def emergencies(db: Db, _: Annotated[User, Depends(current_user)]):
        rows = db.scalars(select(EmergencyEvent).order_by(EmergencyEvent.id.desc()).limit(20)).all()
        return [{"at": (r.at if r.at.tzinfo else r.at.replace(tzinfo=timezone.utc)).timestamp(),
                 "junction": r.junction_id, "approach": r.approach,
                 "source": r.source, "accepted": r.accepted} for r in rows]

    # ----- devices -----
    @app.post("/api/counts", dependencies=[Depends(device)])
    def counts(body: CountsIn, live: Live):
        known(live, body.junction, body.approach)
        if unknown := set(body.counts) - set(PCU):
            raise HTTPException(422, f"Unknown vehicle classes: {sorted(unknown)}")
        live.receive_counts(body.junction, body.approach, body.counts, body.passed)
        accepted = body.emergency and live.request_emergency(body.junction, body.approach, "camera")
        return {"ok": True, "emergency_accepted": bool(accepted)}

    @app.get("/api/hardware/{junction}", dependencies=[Depends(device)])
    def hardware(junction: str, nonce: str, live: Live, config: Config):
        """Signed light states. The Pi sends a fresh nonce to block replayed replies."""
        known(live, junction)
        payload = {"junction": junction, "signals": live.lights[junction], "nonce": nonce[:64]}
        return {**payload, "signature": sign(payload, config.device_key)}

    @app.post("/api/hardware/{junction}/ack", dependencies=[Depends(device)])
    def acknowledge(junction: str, body: AckIn, live: Live):
        known(live, junction)
        live.hardware_seen[junction] = {"at": time.monotonic(), **body.model_dump()}
        return {"ok": True}

    return app


def __getattr__(name: str):
    # Built on first use so that tests can import this module without a .env file.
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
