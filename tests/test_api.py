"""API, security and safety tests.

Module owner: Sheikh Raihan (API, Security, Backend)
"""

import time

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from starlette.websockets import WebSocketDisconnect

from backend.models import SignalEvent, TrafficCount
from backend.safety import SafetyMonitor
from backend.security import sign
from backend.settings import Settings
from tests.conftest import DEVICE_KEY, PASSWORD

DEVICE = {"X-Device-Key": DEVICE_KEY}
J1 = ("Nindar", "Delhi", "Chomu Pulia", "Mansarovar")


def run(client, seconds):
    live = client.app.state.runtime
    for _ in range(seconds):
        live.tick()
    live.flush()
    return live


def test_server_refuses_to_start_without_secrets(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("DEVICE_KEY", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("method,path", [
    ("get", "/api/state"), ("get", "/api/history/J1"), ("get", "/api/emergencies"),
    ("post", "/api/emergency"), ("post", "/api/junctions/J1/control"),
    ("post", "/api/counts"), ("get", "/api/hardware/J1?nonce=x"), ("post", "/api/hardware/J1/ack"),
])
def test_every_endpoint_needs_credentials(client, method, path):
    assert getattr(client, method)(path).status_code == 401


def test_viewer_cannot_control_signals(client, login):
    headers = login("viewer")
    assert client.get("/api/state", headers=headers).status_code == 200
    reply = client.post("/api/junctions/J1/control", json={"mode": "fixed"}, headers=headers)
    assert reply.status_code == 403


def test_repeated_wrong_passwords_are_blocked(client):
    for _ in range(5):
        assert client.post("/api/login", data={"username": "viewer", "password": "x"}).status_code == 401
    reply = client.post("/api/login", data={"username": "viewer", "password": PASSWORD})
    assert reply.status_code == 429


def test_websocket_needs_a_valid_token(client, login):
    with client.websocket_connect("/api/live") as socket:
        socket.send_text("bad token")
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
    with client.websocket_connect("/api/live") as socket:
        socket.send_text(login()["Authorization"].split()[1])
        assert len(socket.receive_json()["junctions"]) == 3


def test_history_is_stored(client, login):
    live = run(client, 120)
    reply = client.get("/api/history/J1", headers=login("viewer")).json()
    assert reply["density"]
    assert sum(a["greens"] for a in reply["approaches"]) >= 2
    with live.database.sessions() as session:
        stored = session.scalar(select(func.sum(TrafficCount.passed)))
        assert session.scalar(select(func.count()).select_from(SignalEvent)) > 0
    assert stored == sum(live.passed.values())


def test_control_loop_survives_database_failure(client, monkeypatch):
    live = client.app.state.runtime
    working = live.database.save

    def broken(_rows):
        raise OSError("down")
    monkeypatch.setattr(live.database, "save", broken)
    run(client, 60)
    assert live.error and live.pending
    monkeypatch.setattr(live.database, "save", working)
    live.flush()
    assert live.error is None and not live.pending


def send_counts(client, approach, **extra):
    body = {"junction": "J1", "approach": approach, "counts": {"car": 4, "bus": 1}, **extra}
    return client.post("/api/counts", json=body, headers=DEVICE)


def test_camera_counts_replace_simulation_and_go_stale(client):
    for approach in J1:
        assert send_counts(client, approach).status_code == 200
    live = run(client, 1)
    assert live.source["J1"] == "camera"
    assert live.queues()["J1"]["Delhi"] == 7.0
    assert not live.is_stale("J1")
    at, counts = live.camera["J1", "Delhi"]
    live.camera["J1", "Delhi"] = (at - 60, counts)
    live.tick()
    assert live.coordinator.controllers["J1"].effective_mode == "fallback"


def test_bad_counts_are_rejected(client):
    assert send_counts(client, "Nowhere").status_code == 404
    assert send_counts(client, "Delhi", counts={"car": -1}).status_code == 422
    assert send_counts(client, "Delhi", counts={"tank": 1}).status_code == 422


def test_camera_emergency_gets_green(client):
    for approach in J1:
        send_counts(client, approach, emergency=approach == "Chomu Pulia")
    live = run(client, 20)
    assert live.lights["J1"]["Chomu Pulia"] == "GREEN"


def test_operator_emergency_and_audit(client, login):
    headers = login()
    body = {"junction": "J2", "approach": "North"}
    assert client.post("/api/emergency", json=body, headers=headers).status_code == 200
    assert client.post("/api/emergency", json={**body, "approach": "East"},
                       headers=headers).status_code == 409
    run(client, 1)
    events = client.get("/api/emergencies", headers=headers).json()
    assert {e["accepted"] for e in events[:2]} == {True, False}


def test_hardware_reply_is_signed(client):
    run(client, 5)
    reply = client.get("/api/hardware/J1?nonce=abc", headers=DEVICE).json()
    signature = reply.pop("signature")
    assert signature == sign(reply, DEVICE_KEY)
    reply["signals"]["Delhi"] = "YELLOW"
    assert signature != sign(reply, DEVICE_KEY)


def test_hardware_ack_marks_pi_online(client, login):
    body = {"signals": dict.fromkeys(J1, "RED"), "state": "applied"}
    assert client.post("/api/hardware/J1/ack", json=body, headers=DEVICE).status_code == 200
    junctions = client.get("/api/state", headers=login()).json()["junctions"]
    assert [j["hardware_online"] for j in junctions] == [True, False, False]


def test_safety_monitor_forces_all_red():
    monitor = SafetyMonitor()
    assert monitor.check("J", {"A": "GREEN", "B": "RED"}) == {"A": "GREEN", "B": "RED"}
    assert set(monitor.check("J", {"A": "GREEN", "B": "GREEN"}).values()) == {"RED"}
    monitor.check("J", {"A": "GREEN", "B": "RED"})
    assert set(monitor.check("J", {"A": "RED", "B": "RED"}).values()) == {"RED"}
    assert len(monitor.faults) == 2


def test_one_tick_is_fast(client):
    started = time.perf_counter()
    run(client, 300)
    assert (time.perf_counter() - started) / 300 < 0.1
