"""Shared pytest fixtures isolating SQLite state per test session/function."""

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.migrations import run_migrations
from app.database.session import reconfigure_database
from app.main import create_app


@pytest.fixture()
def test_app(tmp_path):
    """Configure an isolated SQLite database and FastAPI application instance."""
    db_file = tmp_path / "test_sightguard.db"
    reconfigure_database(f"sqlite:///{db_file.as_posix()}")
    run_migrations()
    return create_app()


@pytest.fixture()
def anon_client(test_app):
    """Provide an unauthenticated TestClient backed by the isolated SQLite DB."""
    with TestClient(test_app) as client:
        yield client


@pytest.fixture()
def isolated_app(test_app):
    """Provide an administrator-authenticated TestClient backed by the isolated SQLite DB."""
    with TestClient(test_app) as client:
        resp = client.post(
            "/api/auth/register",
            json={
                "username": "test_admin",
                "display_name": "Test Administrator",
                "password": "TestAdminPassword!123",
                "role": "administrator",
            },
        )
        assert resp.status_code == 201, resp.text
        token = resp.json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        client.auth_token = token  # type: ignore[attr-defined]
        yield client
