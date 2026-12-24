"""Authentication, roles, device keys and signed hardware commands.

Module owner: Sheikh Raihan (API, Security, Backend)
"""

import hashlib
import hmac
import json
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

ROLES = {"viewer": 0, "operator": 1, "admin": 2}
ALGORITHM = "HS256"
# Checked when the user does not exist, so both cases take the same time.
_DUMMY_HASH = bcrypt.hashpw(b"not a real password", bcrypt.gensalt()).decode()


def hash_password(password: str) -> str:
    if not 10 <= len(password.encode()) <= 72:   # bcrypt reads at most 72 bytes
        raise ValueError("password must be 10 to 72 bytes long")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password: str, stored: str | None) -> bool:
    candidate = password.encode()[:72]
    matches = bcrypt.checkpw(candidate, (stored or _DUMMY_HASH).encode())
    return matches and stored is not None


def create_token(username: str, secret: str, minutes: int) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return jwt.encode({"sub": username, "exp": expires}, secret, ALGORITHM)


def read_token(token: str, secret: str) -> str | None:
    try:
        return jwt.decode(token, secret, [ALGORITHM], options={"require": ["exp", "sub"]})["sub"]
    except jwt.PyJWTError:
        return None


def same_key(given: str | None, expected: str) -> bool:
    return given is not None and hmac.compare_digest(given.encode(), expected.encode())


def sign(payload: dict, key: str) -> str:
    """HMAC over the payload, so a Pi can detect a forged or altered command."""
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


class LoginLimiter:
    """At most `limit` failed logins per address in `window` seconds."""

    def __init__(self, limit: int = 5, window: float = 300) -> None:
        self.limit, self.window = limit, window
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def blocked(self, address: str) -> bool:
        failures = self._failures[address]
        while failures and failures[0] < time.monotonic() - self.window:
            failures.popleft()
        return len(failures) >= self.limit

    def failed(self, address: str) -> None:
        self._failures[address].append(time.monotonic())
