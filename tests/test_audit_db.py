"""Tests for database indexes, audit logging across actions, retention policies, and safe archival."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import app.database.session as db_session
from app.database.models import ArchivedIncident, AuditLog, RevokedToken, SafetyIncident


def test_audit_indexes_and_migrations_recorded(isolated_app):
    """Verify Commit 11 migration, SQLite WAL pragmas, and composite query indexes exist."""
    stats_resp = isolated_app.get("/api/audit/stats")
    assert stats_resp.status_code == 200, stats_resp.text
    stats = stats_resp.json()
    assert stats["journal_mode"].lower() == "wal"
    indexes = set(stats["active_indexes"])
    for expected in (
        "ix_safety_incidents_status_created",
        "ix_detection_events_dedup_detected",
        "ix_monitoring_sessions_camera_started",
        "ix_alert_notifications_cam_status_created",
        "ix_audit_logs_cat_created",
        "ix_audit_logs_resource",
    ):
        assert expected in indexes


def test_auth_camera_config_and_incident_audit_logs_recorded(isolated_app):
    """Verify auth, camera lifecycle, profile config, and incident actions produce audit trails."""
    # Register camera -> camera_registered
    c_resp = isolated_app.post(
        "/api/cameras",
        json={
            "camera_id": "audit-cam-1",
            "name": "Audit Lobby Cam",
            "location": "North Entrance",
            "source_type": "synthetic_test",
        },
    )
    assert c_resp.status_code == 201
    assert isolated_app.post("/api/cameras/audit-cam-1/start").status_code == 200
    assert isolated_app.post("/api/cameras/audit-cam-1/stop").status_code == 200

    # Profile switch -> config audit
    assert isolated_app.post("/api/profiles/healthcare_safety/select").status_code == 200

    # Incident lifecycle -> incident audit
    with db_session.SessionLocal() as db:
        inc = SafetyIncident(
            profile_slug="workplace_safety",
            incident_type="fall_candidate",
            severity="HIGH",
            status="open",
            summary="Audit lifecycle incident",
            requires_verification=True,
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        inc_id = inc.id

    assert (
        isolated_app.post(
            f"/api/behaviour/incidents/{inc_id}/acknowledge",
            json={"acknowledged_by": "test_admin"},
        ).status_code
        == 200
    )
    assert (
        isolated_app.post(
            f"/api/incidents/{inc_id}/resolve",
            json={"resolution_notes": "Verified false alarm", "actor": "test_admin"},
        ).status_code
        == 200
    )

    inc_logs = isolated_app.get(f"/api/audit/incidents/{inc_id}").json()
    inc_actions = [row["action"] for row in inc_logs]
    assert "incident_acknowledged" in inc_actions
    assert "incident_resolved" in inc_actions

    cam_logs = isolated_app.get("/api/audit/logs", params={"category": "camera"}).json()
    cam_actions = [row["action"] for row in cam_logs]
    assert "camera_registered" in cam_actions
    assert "camera_started" in cam_actions
    assert "camera_stopped" in cam_actions

    cfg_logs = isolated_app.get("/api/audit/logs", params={"category": "config"}).json()
    assert any(row["action"] == "safety_profile_selected" for row in cfg_logs)


def test_retention_policy_safe_archival_and_token_cleanup(isolated_app):
    """Verify safe archival moves aged resolved incidents while keeping unresolved ones intact."""
    old_ts = datetime.now(timezone.utc) - timedelta(days=120)
    with db_session.SessionLocal() as db:
        old_resolved = SafetyIncident(
            profile_slug="workplace_safety",
            incident_type="restricted_zone_entry",
            severity="MEDIUM",
            status="resolved",
            summary="Old resolved incident ready for archival",
            resolution_notes="Closed safely",
            resolved_at=old_ts,
            created_at=old_ts,
        )
        active_open = SafetyIncident(
            profile_slug="workplace_safety",
            incident_type="fall_candidate",
            severity="HIGH",
            status="open",
            summary="Open incident must never be archived",
            created_at=old_ts,
        )
        expired_tok = RevokedToken(
            jti="expired-test-jti-123",
            expires_at=datetime.now(timezone.utc) - timedelta(days=2),
        )
        old_log = AuditLog(
            category="auth",
            action="old_login",
            actor_username="legacy_user",
            resource_type="user",
            created_at=datetime.now(timezone.utc) - timedelta(days=200),
        )
        db.add_all([old_resolved, active_open, expired_tok, old_log])
        db.commit()

    # Update retention window
    ret_resp = isolated_app.put(
        "/api/audit/retention",
        json={"audit_log_retention_days": 90, "incident_archive_days": 60},
    )
    assert ret_resp.status_code == 200
    assert ret_resp.json()["incident_archive_days"] == 60

    maint_resp = isolated_app.post("/api/audit/maintenance")
    assert maint_resp.status_code == 200
    summary = maint_resp.json()
    assert summary["archived_incidents"] == 1
    assert summary["purged_revoked_tokens"] == 1
    assert summary["purged_audit_logs"] == 1

    archives_resp = isolated_app.get("/api/audit/archives")
    assert archives_resp.status_code == 200
    archives = archives_resp.json()
    assert len(archives) == 1
    assert archives[0]["summary"] == "Old resolved incident ready for archival"
    assert archives[0]["resolution_notes"] == "Closed safely"

    # Open incident remains in active safety_incidents table
    with db_session.SessionLocal() as db:
        remaining = db.query(SafetyIncident).all()
        assert len(remaining) == 1
        assert remaining[0].summary == "Open incident must never be archived"
        assert db.query(ArchivedIncident).count() == 1
