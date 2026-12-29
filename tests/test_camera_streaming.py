"""Unit and integration tests for webcam capture, frame pipeline, and WebSocket streaming."""

import base64
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from app.core.config import get_settings
import app.database.session as db_session
from app.database.models import MonitoringSession
from app.vision.camera import camera_manager, generate_synthetic_test_frame
from app.vision.pipeline import decode_base64_frame, decode_image_bytes, encode_frame_jpeg


def _make_mock_jpeg_bytes(width: int = 320, height: int = 240) -> bytes:
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.rectangle(frame, (80, 40), (220, 210), (255, 180, 60), -1)
    ok, buf = cv2.imencode(".jpg", frame)
    assert ok
    return buf.tobytes()


def test_frame_encoding_and_decoding_roundtrip():
    frame = generate_synthetic_test_frame(3, width=1280, height=720)
    b64 = encode_frame_jpeg(frame, quality=80, max_width=640)
    decoded = decode_base64_frame(f"data:image/jpeg;base64,{b64}")
    assert decoded is not None
    assert decoded.shape[1] == 640
    assert decoded.shape[0] == 360
    assert decode_image_bytes(b"not-an-image") is None


def test_camera_rest_lifecycle_and_unavailable_opencv_guard(isolated_app):
    camera_manager.stop()

    class _ClosedCap:
        def isOpened(self):
            return False

        def release(self):
            pass

    with patch("app.vision.camera._open_capture", return_value=_ClosedCap()):
        devices_res = isolated_app.get("/api/camera/devices")
        assert devices_res.status_code == 200
        assert isinstance(devices_res.json(), list)

        # Starting OpenCV camera without hardware must fail explicitly rather than faking live camera
        fail_res = isolated_app.post(
            "/api/camera/start",
            json={"source": "opencv_webcam", "device_index": 0},
        )
        assert fail_res.status_code == 409

    # Start browser_webcam session
    start_res = isolated_app.post(
        "/api/camera/start",
        json={"source": "browser_webcam", "device_index": 0, "device_label": "Mock Camera"},
    )
    assert start_res.status_code == 200
    started = start_res.json()
    assert started["running"] is True
    assert started["source"] == "browser_webcam"
    assert started["is_test_mode"] is False
    session_id = started["session_id"]
    assert session_id is not None

    # Analyze a single mocked frame synchronously
    b64_frame = base64.b64encode(_make_mock_jpeg_bytes()).decode("ascii")
    frame_res = isolated_app.post(
        "/api/camera/analyze-frame",
        json={"frame_jpeg": b64_frame, "include_frame_jpeg": True},
    )
    assert frame_res.status_code == 200
    telemetry = frame_res.json()
    assert telemetry["frames_processed"] == 1
    assert telemetry["session_id"] == session_id
    assert telemetry["frame_width"] == 320
    assert telemetry["frame_height"] == 240
    assert "frame_jpeg" in telemetry

    # Invalid frame fails with 422
    bad_res = isolated_app.post("/api/camera/analyze-frame", json={"frame_jpeg": "not_valid_base64!!"})
    assert bad_res.status_code == 422

    # Stop closes DB session cleanly
    stop_res = isolated_app.post("/api/camera/stop")
    assert stop_res.status_code == 200
    assert stop_res.json()["running"] is False

    with db_session.SessionLocal() as db:
        row = db.get(MonitoringSession, session_id)
        assert row is not None
        assert row.status == "stopped"
        assert row.frames_processed == 1
        assert row.ended_at is not None


def test_websocket_streaming_binary_and_json_frames_no_disk_recording(isolated_app):
    camera_manager.stop()
    evidence_dir = Path(get_settings().resolved_evidence_dir)
    before_files = set(evidence_dir.rglob("*"))

    raw_jpeg = _make_mock_jpeg_bytes()
    b64_jpeg = base64.b64encode(raw_jpeg).decode("ascii")

    with isolated_app.websocket_connect("/ws/stream") as ws:
        initial = ws.receive_json()
        assert initial["type"] == "status"
        assert initial["running"] is False

        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"

        # Start browser webcam mode
        ws.send_json({"type": "start", "source": "browser_webcam", "device_label": "Mock Cam"})
        started = ws.receive_json()
        assert started["type"] == "status"
        assert started["running"] is True
        session_id = started["session_id"]

        # Send binary JPEG frame
        ws.send_bytes(raw_jpeg)
        t1 = ws.receive_json()
        assert t1["type"] == "frame"
        assert t1["frames_processed"] == 1
        assert t1["camera_source"] == "browser_webcam"
        assert t1["is_test_mode"] is False

        # Send JSON base64 frame
        ws.send_json({"type": "frame", "frame_jpeg": b64_jpeg, "return_frame": True})
        t2 = ws.receive_json()
        assert t2["type"] == "frame"
        assert t2["frames_processed"] == 2
        assert "frame_jpeg" in t2

        # Send invalid payloads without crashing connection
        ws.send_text("{bad-json")
        err1 = ws.receive_json()
        assert err1["type"] == "error"

        ws.send_bytes(b"corrupted-bytes")
        err2 = ws.receive_json()
        assert err2["type"] == "error"

    # Disconnecting the final browser_webcam WebSocket closes the session cleanly
    status_after = isolated_app.get("/api/camera/status").json()
    assert status_after["running"] is False

    with db_session.SessionLocal() as db:
        row = db.get(MonitoringSession, session_id)
        assert row is not None
        assert row.status == "stopped"
        assert row.frames_processed == 2

    # Privacy guarantee: no video or image files persisted by default
    after_files = set(evidence_dir.rglob("*"))
    assert after_files == before_files


def test_synthetic_test_mode_explicitly_labeled(isolated_app):
    camera_manager.stop()
    res = isolated_app.post("/api/camera/start", json={"source": "synthetic_test"})
    assert res.status_code == 200
    body = res.json()
    assert body["running"] is True
    assert body["is_test_mode"] is True
    assert body["source"] == "synthetic_test"
    camera_manager.stop()
