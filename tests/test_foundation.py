"""Foundation tests: database schema, migrations, seeded profiles, health & CORS."""

from sqlalchemy import inspect, select

import app.database.session as db_session
from app.database import models


def test_health_endpoint_reports_ok_and_active_profile(isolated_app):
    res = isolated_app.get("/api/health")
    assert res.status_code == 200
    payload = res.json()
    assert payload["status"] == "ok"
    assert payload["database_connected"] is True
    assert payload["active_profile_slug"] == "workplace_safety"


def test_system_capabilities_reports_five_profiles_and_privacy_defaults(isolated_app):
    res = isolated_app.get("/api/system/capabilities")
    assert res.status_code == 200
    data = res.json()
    assert data["local_processing_only"] is True
    assert data["continuous_recording_enabled"] is False
    assert data["external_upload_allowed"] is False
    assert data["facial_recognition_enabled"] is False
    assert data["biometric_identification_enabled"] is False
    slugs = [p["slug"] for p in data["available_profiles"]]
    assert slugs == [
        "workplace_safety",
        "visual_assistance",
        "classroom_intelligence",
        "human_activity",
        "multipurpose_cv",
    ]
    assert len(data["limitations"]) >= 4


def test_database_tables_and_defaults_seeded(isolated_app):
    inspector = inspect(db_session.engine)
    table_names = set(inspector.get_table_names())
    expected = {
        "schema_migrations",
        "users",
        "intelligence_profiles",
        "monitoring_sessions",
        "detection_events",
        "activity_records",
        "safety_incidents",
        "analytics_snapshots",
        "chat_messages",
        "consent_records",
        "incident_evidence",
    }
    assert expected.issubset(table_names)

    with db_session.SessionLocal() as db:
        consents = {c.purpose: c.granted for c in db.scalars(select(models.ConsentRecord)).all()}
        assert consents["incident_snapshots"] is False
        assert consents["voice_processing"] is False
        assert consents["analytics_retention"] is True


def test_cors_headers_enabled_for_vite_origin(isolated_app):
    res = isolated_app.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert res.status_code in (200, 204)
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"
