"""Unit and integration tests for Commit 9 database-backed analytics & exports."""

from datetime import datetime, timedelta, timezone

import app.database.session as db_session
from app.database.models import DetectionEvent, MonitoringSession, SafetyIncident


def test_analytics_returns_exact_zeros_on_empty_database(isolated_app):
    res = isolated_app.get("/api/analytics/overview")
    assert res.status_code == 200
    body = res.json()
    assert body["total_incidents"] == 0
    assert body["resolved_incidents"] == 0
    assert body["pending_incidents"] == 0
    assert body["trends_by_date"] == []
    assert body["camera_analytics"] == []
    assert body["event_type_distribution"] == []
    assert body["monitoring_uptime_seconds"] == 0.0


def test_analytics_computes_real_counts_date_filters_and_exports(isolated_app):
    now = datetime.now(timezone.utc)
    yesterday = now - timedelta(days=1)

    with db_session.SessionLocal() as db:
        s1 = MonitoringSession(
            profile_slug="workplace_safety",
            camera_source="browser_webcam",
            camera_id="cam-a",
            device_index=0,
            device_label="Cam A",
            status="stopped",
            frames_processed=120,
            avg_fps=12.0,
            started_at=yesterday - timedelta(minutes=2),
            ended_at=yesterday,
        )
        s2 = MonitoringSession(
            profile_slug="workplace_safety",
            camera_source="browser_webcam",
            camera_id="cam-b",
            device_index=1,
            device_label="Cam B",
            status="stopped",
            frames_processed=60,
            avg_fps=10.0,
            started_at=now - timedelta(minutes=1),
            ended_at=now,
        )
        db.add_all([s1, s2])
        db.flush()

        ev1 = DetectionEvent(
            session_id=s1.id,
            profile_slug="workplace_safety",
            event_type="restricted_zone_breach",
            category="behaviour",
            severity="critical",
            title="Zone Breach",
            description="Zone breach",
            confidence=0.90,
            metadata_json={"risk_level": "HIGH", "camera_id": "cam-a"},
            created_at=yesterday,
        )
        ev2 = DetectionEvent(
            session_id=s2.id,
            profile_slug="workplace_safety",
            event_type="loitering_detected",
            category="behaviour",
            severity="warning",
            title="Loitering",
            description="Loitering",
            confidence=0.80,
            metadata_json={"risk_level": "MEDIUM", "camera_id": "cam-b"},
            created_at=now,
        )
        db.add_all([ev1, ev2])
        db.flush()

        inc1 = SafetyIncident(
            session_id=s1.id,
            event_id=ev1.id,
            profile_slug="workplace_safety",
            incident_type="restricted_zone_breach",
            severity="HIGH",
            status="resolved",
            summary="Resolved breach",
            created_at=yesterday,
            resolved_at=yesterday,
        )
        inc2 = SafetyIncident(
            session_id=s2.id,
            event_id=ev2.id,
            profile_slug="workplace_safety",
            incident_type="loitering_detected",
            severity="MEDIUM",
            status="open",
            summary="Open loitering",
            created_at=now,
        )
        db.add_all([inc1, inc2])
        db.commit()

    overview = isolated_app.get("/api/analytics/overview").json()
    assert overview["total_incidents"] == 2
    assert overview["resolved_incidents"] == 1
    assert overview["pending_incidents"] == 1
    assert overview["total_frames_processed"] == 180
    assert overview["monitoring_uptime_seconds"] >= 179.0
    assert len(overview["trends_by_date"]) == 2
    assert len(overview["camera_analytics"]) == 2

    # Date filter strictly narrows to today
    today_str = now.strftime("%Y-%m-%d")
    filtered = isolated_app.get(
        f"/api/analytics/overview?start_date={today_str}&end_date={today_str}"
    ).json()
    assert filtered["total_incidents"] == 1
    assert filtered["pending_incidents"] == 1

    # Invalid range fails with 422
    bad_range = isolated_app.get(
        "/api/analytics/overview?start_date=2026-12-30&end_date=2026-12-01"
    )
    assert bad_range.status_code == 422

    # CSV and JSON exports
    csv_res = isolated_app.get("/api/analytics/report.csv")
    assert csv_res.status_code == 200
    assert "total_incidents,2" in csv_res.text

    json_res = isolated_app.get("/api/analytics/report.json")
    assert json_res.status_code == 200
    assert '"total_incidents": 2' in json_res.text
