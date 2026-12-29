"""Tests for Commit 15 production readiness: readiness probe, JSON logging, and safe 500 error masking."""

from __future__ import annotations

import json
import logging

from fastapi.testclient import TestClient

from app.core.logging import JsonLogFormatter
from app.main import create_app


def test_readiness_endpoint_and_json_logging(isolated_app):
    """Verify /api/health/ready reports readiness and JsonLogFormatter produces valid JSON."""
    resp = isolated_app.get("/api/health/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ready"] is True
    assert body["database_connected"] is True
    assert body["local_processing_only"] is True

    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="sightguard.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=25,
        msg="readiness check verified",
        args=(),
        exc_info=None,
    )
    parsed = json.loads(formatter.format(record))
    assert parsed["level"] == "INFO"
    assert parsed["message"] == "readiness check verified"
    assert "timestamp" in parsed


def test_unhandled_exception_returns_safe_500_without_traceback_leak():
    """Verify create_app() global exception handler masks stack traces cleanly."""
    app = create_app()

    @app.get("/api/test-boom")
    def boom():
        raise RuntimeError("sensitive internal connection string leak")

    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.get("/api/test-boom")
        assert r.status_code == 500
        assert r.json() == {"detail": "Internal server error."}
        assert "sensitive internal connection string leak" not in r.text
