"""Unit and integration tests for Commit 7 multi-camera registration, isolation & streaming."""

from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from app.activity.behaviour import BehaviourConfig
import app.database.session as db_session
from app.database.models import MonitoringSession
from app.services.notification_service import notification_service
from app.vision.multi_camera import multi_camera_manager
from app.vision.shared_engine import shared_vision_engine


def _pose_inside():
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


def test_camera_registration_enable_disable_and_fault_isolation(isolated_app):
    multi_camera_manager.shutdown()

    # Seeded default camera exists
    initial = isolated_app.get("/api/cameras").json()
    assert any(c["camera_id"] == "cam-primary" for c in initial)

    # Register two new cameras
    r1 = isolated_app.post(
        "/api/cameras",
        json={
            "camera_id": "cam-east",
            "name": "East Corridor",
            "location": "East Wing",
            "source_type": "synthetic_test",
        },
    )
    assert r1.status_code == 201
    assert r1.json()["camera_id"] == "cam-east"

    dup = isolated_app.post(
        "/api/cameras",
        json={"camera_id": "cam-east", "name": "Dup", "location": "X", "source_type": "synthetic_test"},
    )
    assert dup.status_code == 409

    r2 = isolated_app.post(
        "/api/cameras",
        json={
            "camera_id": "cam-broken",
            "name": "Broken OpenCV Cam",
            "location": "Loading Dock",
            "source_type": "opencv_webcam",
            "device_index": 3,
        },
    )
    assert r2.status_code == 201

    # Start healthy synthetic camera
    s_east = isolated_app.post("/api/cameras/cam-east/start")
    assert s_east.status_code == 200
    assert s_east.json()["running"] is True

    # Failing OpenCV camera degrades ONLY cam-broken; cam-east remains running!
    class _ClosedCap:
        def isOpened(self):
            return False

        def release(self):
            pass

    with patch("app.vision.multi_camera._open_capture", return_value=_ClosedCap()):
        fail_start = isolated_app.post("/api/cameras/cam-broken/start")
        assert fail_start.status_code == 409

    health = isolated_app.get("/api/cameras/health").json()
    assert health["active_cameras"] >= 1
    assert health["degraded_cameras"] == 1
    east_after = next(c for c in health["cameras"] if c["camera_id"] == "cam-east")
    assert east_after["running"] is True
    assert len(health["platform_notes"]) >= 2

    # Disabling a running camera stops it cleanly and blocks restart
    dis_res = isolated_app.post("/api/cameras/cam-east/disable")
    assert dis_res.status_code == 200
    assert dis_res.json()["enabled"] is False
    assert dis_res.json()["running"] is False

    blocked_start = isolated_app.post("/api/cameras/cam-east/start")
    assert blocked_start.status_code == 409

    en_res = isolated_app.post("/api/cameras/cam-east/enable")
    assert en_res.status_code == 200
    assert en_res.json()["enabled"] is True

    del_res = isolated_app.delete("/api/cameras/cam-broken")
    assert del_res.status_code == 200
    multi_camera_manager.shutdown()


def test_independent_camera_websockets_and_camera_specific_incidents(isolated_app):
    multi_camera_manager.shutdown()
    notification_service.reset_cooldowns()

    isolated_app.post(
        "/api/cameras",
        json={
            "camera_id": "cam-gate-a",
            "name": "Gate A",
            "location": "North",
            "source_type": "browser_webcam",
        },
    )
    isolated_app.post(
        "/api/cameras",
        json={
            "camera_id": "cam-gate-b",
            "name": "Gate B",
            "location": "South",
            "source_type": "browser_webcam",
        },
    )

    isolated_app.post(
        "/api/behaviour/config",
        json={
            "min_consecutive_frames": 2,
            "restricted_zone_polygon": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]],
            "cooldown_seconds": 30.0,
        },
    )

    class _ZoneLandmarker:
        def detect(self, _mp_image):
            return SimpleNamespace(pose_landmarks=[_pose_inside()])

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

        # Connect independent WebSockets for cam-gate-a and cam-gate-b
        with isolated_app.websocket_connect("/ws/stream/cam-gate-a") as ws_a, isolated_app.websocket_connect(
            "/ws/stream/cam-gate-b"
        ) as ws_b:
            _ = ws_a.receive_json()
            _ = ws_b.receive_json()

            # Two frames on Gate A -> triggers Gate A incident only
            ws_a.send_bytes(raw_jpeg)
            t_a1 = ws_a.receive_json()
            assert t_a1["camera_id"] == "cam-gate-a"

            ws_a.send_bytes(raw_jpeg)
            t_a2 = ws_a.receive_json()
            assert len(t_a2["profile_insights"]["behaviour_events"]) == 1
            assert t_a2["profile_insights"]["behaviour_events"][0]["camera_id"] == "cam-gate-a"

            # One frame on Gate B -> separate tracker & 0 incidents yet
            ws_b.send_bytes(raw_jpeg)
            t_b1 = ws_b.receive_json()
            assert t_b1["camera_id"] == "cam-gate-b"
            assert t_b1["frames_processed"] == 1
            assert t_b1["profile_insights"]["behaviour_events"] == []

        inc_a = isolated_app.get("/api/cameras/cam-gate-a/incidents").json()
        inc_b = isolated_app.get("/api/cameras/cam-gate-b/incidents").json()
        assert len(inc_a) == 1
        assert inc_a[0]["camera_id"] == "cam-gate-a"
        assert inc_b == []

        with db_session.SessionLocal() as db:
            sessions_a = db.query(MonitoringSession).filter_by(camera_id="cam-gate-a").all()
            sessions_b = db.query(MonitoringSession).filter_by(camera_id="cam-gate-b").all()
            assert len(sessions_a) == 1 and sessions_a[0].frames_processed == 2
            assert len(sessions_b) == 1 and sessions_b[0].frames_processed == 1
    finally:
        shared_vision_engine.pose_estimator._landmarker = orig_landmarker
        shared_vision_engine.pose_estimator.model_loaded = orig_loaded
        shared_vision_engine.pose_estimator.status = orig_status
        shared_vision_engine.tracker.reset()
        shared_vision_engine.behaviour_engine.reset_state()
        shared_vision_engine.behaviour_engine.update_config(BehaviourConfig().to_dict())
        multi_camera_manager.shutdown()
