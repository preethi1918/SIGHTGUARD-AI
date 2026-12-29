"""Unit and integration tests for Commit 5 alert routing & notification system."""

from types import SimpleNamespace

import cv2
import numpy as np

from app.activity.behaviour import BehaviourConfig
import app.database.session as db_session
from app.database.models import AlertNotification, SafetyIncident
from app.services.notification_service import notification_service
from app.vision.camera import camera_manager
from app.vision.shared_engine import shared_vision_engine


def _pose_inside_zone():
    pts = {i: (0.5, 0.5, 0.0, 0.92, 0.92) for i in range(33)}
    pts[0] = (0.5, 0.16, 0.0, 0.92, 0.92)
    pts[11] = (0.45, 0.27, 0.0, 0.92, 0.92)
    pts[12] = (0.55, 0.27, 0.0, 0.92, 0.92)
    pts[23] = (0.47, 0.52, 0.0, 0.92, 0.92)
    pts[24] = (0.53, 0.52, 0.0, 0.92, 0.92)
    pts[25] = (0.47, 0.72, 0.0, 0.92, 0.92)
    pts[26] = (0.53, 0.72, 0.0, 0.92, 0.92)
    pts[27] = (0.47, 0.90, 0.0, 0.92, 0.92)
    pts[28] = (0.53, 0.90, 0.0, 0.92, 0.92)
    return [
        SimpleNamespace(x=x, y=y, z=z, visibility=v, presence=p)
        for i in range(33)
        for (x, y, z, v, p) in [pts[i]]
    ]


def test_notifications_only_created_from_verified_events_and_respect_cooldown(isolated_app):
    camera_manager.stop()
    notification_service.reset_cooldowns()

    # Empty initially - no fabricated alerts
    assert isolated_app.get("/api/notifications").json() == []
    assert isolated_app.get("/api/notifications/unread-count").json()["unread_count"] == 0

    # Configure behaviour & notification settings
    isolated_app.post(
        "/api/behaviour/config",
        json={
            "min_consecutive_frames": 2,
            "restricted_zone_polygon": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]],
            "cooldown_seconds": 0.5,
        },
    )
    settings_res = isolated_app.put(
        "/api/notifications/settings",
        json={
            "sound_enabled": True,
            "browser_notifications_enabled": True,
            "min_severity": "LOW",
            "cooldown_seconds": 60.0,
        },
    )
    assert settings_res.status_code == 200
    assert settings_res.json()["browser_notifications_enabled"] is True

    class _ZoneLandmarker:
        def detect(self, _mp_image):
            return SimpleNamespace(pose_landmarks=[_pose_inside_zone()])

        def close(self):
            pass

    orig_landmarker = shared_vision_engine.pose_estimator._landmarker
    orig_loaded = shared_vision_engine.pose_estimator.model_loaded
    orig_status = shared_vision_engine.pose_estimator.status

    try:
        shared_vision_engine.tracker.reset()
        shared_vision_engine.behaviour_engine.reset_state()
        shared_vision_engine.pose_estimator._landmarker = _ZoneLandmarker()
        shared_vision_engine.pose_estimator.model_loaded = True
        shared_vision_engine.pose_estimator.status = "ready"

        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        ok, buf = cv2.imencode(".jpg", frame)
        assert ok
        raw_jpeg = buf.tobytes()

        with isolated_app.websocket_connect("/ws/stream") as ws:
            _ = ws.receive_json()
            ws.send_bytes(raw_jpeg)
            t1 = ws.receive_json()
            assert t1["profile_insights"]["alerts"] == []

            ws.send_bytes(raw_jpeg)
            t2 = ws.receive_json()
            alerts = t2["profile_insights"]["alerts"]
            assert len(alerts) == 1
            assert alerts[0]["severity"] in ("MEDIUM", "HIGH")
            assert "browser_push" in alerts[0]["channels"]
            assert "sound_chime" in alerts[0]["channels"]

        # Verify DB persistence and unread badge
        list_res = isolated_app.get("/api/notifications")
        assert list_res.status_code == 200
        items = list_res.json()
        assert len(items) == 1
        notif_id = items[0]["id"]
        inc_id = items[0]["incident_id"]

        # Direct duplicate dispatch within cooldown is suppressed
        dup = notification_service.dispatch_verified_alert(
            incident_id=inc_id,
            session_id=None,
            camera_id=items[0]["camera_id"],
            event_type=items[0]["event_type"],
            severity=items[0]["severity"],
            title="Dup",
            message="Dup",
            confidence=0.9,
            track_id=1,
        )
        assert dup is None

        # Acknowledge & resolve syncs SafetyIncident status
        ack_res = isolated_app.post(
            f"/api/notifications/{notif_id}/acknowledge",
            json={"acknowledged_by": "manager1"},
        )
        assert ack_res.status_code == 200
        assert ack_res.json()["status"] == "acknowledged"

        res_res = isolated_app.post(f"/api/notifications/{notif_id}/resolve")
        assert res_res.status_code == 200
        assert res_res.json()["status"] == "resolved"

        with db_session.SessionLocal() as db:
            inc = db.get(SafetyIncident, inc_id)
            assert inc is not None
            assert inc.status == "resolved"
    finally:
        shared_vision_engine.pose_estimator._landmarker = orig_landmarker
        shared_vision_engine.pose_estimator.model_loaded = orig_loaded
        shared_vision_engine.pose_estimator.status = orig_status
        shared_vision_engine.tracker.reset()
        shared_vision_engine.behaviour_engine.reset_state()
        shared_vision_engine.behaviour_engine.update_config(BehaviourConfig().to_dict())
        camera_manager.stop()


def test_camera_muting_and_severity_routing_filters(isolated_app):
    notification_service.reset_cooldowns()
    isolated_app.put(
        "/api/notifications/settings",
        json={
            "min_severity": "HIGH",
            "muted_cameras_json": ["opencv_webcam:2"],
            "cooldown_seconds": 0.0,
            "camera_routes_json": {
                "browser_webcam:0": {"min_severity": "MEDIUM", "channels": ["in_app", "sound_chime"]}
            },
        },
    )

    # Muted camera -> suppressed
    muted = notification_service.dispatch_verified_alert(
        incident_id=None,
        session_id=None,
        camera_id="opencv_webcam:2",
        event_type="restricted_zone_breach",
        severity="HIGH",
        title="Muted",
        message="Muted",
        confidence=0.9,
    )
    assert muted is None

    # Default route requires HIGH -> MEDIUM blocked
    blocked_low = notification_service.dispatch_verified_alert(
        incident_id=None,
        session_id=None,
        camera_id="browser_webcam:1",
        event_type="loitering_detected",
        severity="MEDIUM",
        title="Skipped",
        message="Skipped",
        confidence=0.8,
    )
    assert blocked_low is None

    # Routed camera allows MEDIUM
    routed = notification_service.dispatch_verified_alert(
        incident_id=None,
        session_id=None,
        camera_id="browser_webcam:0",
        event_type="loitering_detected",
        severity="MEDIUM",
        title="Routed Alert",
        message="Loitering detected",
        confidence=0.82,
    )
    assert routed is not None
    assert routed["channels"] == ["in_app", "sound_chime"]

    with db_session.SessionLocal() as db:
        assert db.query(AlertNotification).count() == 1
