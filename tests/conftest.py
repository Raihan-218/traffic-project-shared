"""Shared test setup.

Module owner: Vaibhav Malav (Testing)
"""

import os

import pytest
from fastapi.testclient import TestClient

from backend.create_user import save_user
from backend.main import create_app
from backend.settings import Settings

DEVICE_KEY = "device-key-for-tests-only-0123456789"
PASSWORD = "test-password-123"


@pytest.fixture
def client(tmp_path):
    # Set TEST_DATABASE_URL to run the same tests on an EMPTY PostgreSQL database.
    url = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    settings = Settings(_env_file=None, database_url=url, run_loop=False, device_key=DEVICE_KEY,
                        jwt_secret="jwt-secret-for-tests-only-0123456789")
    with TestClient(create_app(settings)) as test_client:
        for name in ("viewer", "operator"):
            save_user(test_client.app.state.database, name, PASSWORD, name)
        yield test_client


@pytest.fixture
def login(client):
    def headers(name="operator"):
        reply = client.post("/api/login", data={"username": name, "password": PASSWORD})
        assert reply.status_code == 200
        return {"Authorization": f"Bearer {reply.json()['access_token']}"}
    return headers
