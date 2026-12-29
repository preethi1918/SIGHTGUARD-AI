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
def isolated_app(tmp_path):
    """Provide a FastAPI app and TestClient backed by a fresh temporary SQLite DB."""
    db_file = tmp_path / "test_sightguard.db"
    reconfigure_database(f"sqlite:///{db_file.as_posix()}")
    run_migrations()
    app = create_app()
    with TestClient(app) as client:
        yield client
