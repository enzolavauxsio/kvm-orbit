"""Pytest fixtures providing isolated SQLite database and mock KVM driver."""

import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path: Path):
    db_path = tmp_path / "test_kvm.db"
    os.environ["KVM_DRIVER"] = "mock"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-pytest-only-123456"

    from app.config import get_settings
    from app.database import init_engine
    from app.drivers.factory import get_driver
    from app.main import create_app

    get_settings.cache_clear()
    get_driver.cache_clear()
    init_engine(os.environ["DATABASE_URL"])

    app = create_app(enable_background_telemetry=False)
    with TestClient(app) as test_client:
        yield test_client

    get_driver.cache_clear()
    get_settings.cache_clear()


def login_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
