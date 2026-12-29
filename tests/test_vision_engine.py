"""Tests for Commit 3 AI Vision Engine, MediaPipe PoseLandmarker integration, posture & activity."""

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from app.activity.foundation import KinematicActivityClassifier
from app.core.config import get_settings
from app.detection.pose_estimator import PoseEstimator
from app.detection.posture_analyzer import MovementAnalyzer, analyze_posture, compute_angle_degrees
from app.vision.camera import camera_manager
from app.vision.pipeline import FrameContext
from app.vision.shared_engine import SharedVisionEngine, shared_vision_engine


def _blank_frame(width: int = 640, height: int = 480) -> np.ndarray:
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:] = (32, 24, 16)
    return frame


def _make_landmarks(pose_kind: str = "standing", visibility: float = 0.92):
    """Build 33 normalized MediaPipe-compatible landmark objects for deterministic tests."""
    pts = {i: (0.5, 0.5, 0.0, visibility, visibility) for i in range(33)}

    if pose_kind == "standing":
        pts[0] = (0.50, 0.14, 0.0, visibility, visibility)
        pts[11] = (0.44, 0.25, 0.0, visibility, visibility)
        pts[12] = (0.56, 0.25, 0.0, visibility, visibility)
        pts[15] = (0.42, 0.48, 0.0, visibility, visibility)
        pts[16] = (0.58, 0.48, 0.0, visibility, visibility)
        pts[23] = (0.46, 0.52, 0.0, visibility, visibility)
        pts[24] = (0.54, 0.52, 0.0, visibility, visibility)
        pts[25] = (0.46, 0.72, 0.0, visibility, visibility)
        pts[26] = (0.54, 0.72, 0.0, visibility, visibility)
        pts[27] = (0.46, 0.90, 0.0, visibility, visibility)
        pts[28] = (0.54, 0.90, 0.0, visibility, visibility)
    elif pose_kind == "sitting":
        pts[0] = (0.50, 0.24, 0.0, visibility, visibility)
        pts[11] = (0.45, 0.34, 0.0, visibility, visibility)
        pts[12] = (0.55, 0.34, 0.0, visibility, visibility)
        pts[15] = (0.44, 0.52, 0.0, visibility, visibility)
        pts[16] = (0.56, 0.52, 0.0, visibility, visibility)
        pts[23] = (0.46, 0.58, 0.0, visibility, visibility)
        pts[24] = (0.54, 0.58, 0.0, visibility, visibility)
        pts[25] = (0.58, 0.60, 0.0, visibility, visibility)  # knee forward -> ~90 deg knee angle
        pts[26] = (0.64, 0.60, 0.0, visibility, visibility)
        pts[27] = (0.58, 0.85, 0.0, visibility, visibility)
        pts[28] = (0.64, 0.85, 0.0, visibility, visibility)
    elif pose_kind == "waving":
        pts[0] = (0.50, 0.16, 0.0, visibility, visibility)
        pts[11] = (0.44, 0.28, 0.0, visibility, visibility)
        pts[12] = (0.56, 0.28, 0.0, visibility, visibility)
        pts[15] = (0.42, 0.48, 0.0, visibility, visibility)
        pts[16] = (0.64, 0.12, 0.0, visibility, visibility)  # right wrist well above shoulder
        pts[23] = (0.46, 0.54, 0.0, visibility, visibility)
        pts[24] = (0.54, 0.54, 0.0, visibility, visibility)
        pts[25] = (0.46, 0.72, 0.0, visibility, visibility)
        pts[26] = (0.54, 0.72, 0.0, visibility, visibility)
        pts[27] = (0.46, 0.90, 0.0, visibility, visibility)
        pts[28] = (0.54, 0.90, 0.0, visibility, visibility)
    elif pose_kind == "bending":
        pts[0] = (0.64, 0.36, 0.0, visibility, visibility)
        pts[11] = (0.58, 0.38, 0.0, visibility, visibility)
        pts[12] = (0.62, 0.40, 0.0, visibility, visibility)
        pts[15] = (0.60, 0.58, 0.0, visibility, visibility)
        pts[16] = (0.63, 0.60, 0.0, visibility, visibility)
        pts[23] = (0.44, 0.54, 0.0, visibility, visibility)
        pts[24] = (0.46, 0.54, 0.0, visibility, visibility)
        pts[25] = (0.45, 0.73, 0.0, visibility, visibility)
        pts[26] = (0.47, 0.73, 0.0, visibility, visibility)
        pts[27] = (0.45, 0.90, 0.0, visibility, visibility)
        pts[28] = (0.47, 0.90, 0.0, visibility, visibility)
    elif pose_kind == "lying_down":
        pts[0] = (0.20, 0.76, 0.0, visibility, visibility)
        pts[11] = (0.30, 0.78, 0.0, visibility, visibility)
        pts[12] = (0.30, 0.82, 0.0, visibility, visibility)
        pts[15] = (0.35, 0.78, 0.0, visibility, visibility)
        pts[16] = (0.35, 0.82, 0.0, visibility, visibility)
        pts[23] = (0.55, 0.80, 0.0, visibility, visibility)
        pts[24] = (0.55, 0.84, 0.0, visibility, visibility)
        pts[25] = (0.72, 0.80, 0.0, visibility, visibility)
        pts[26] = (0.72, 0.84, 0.0, visibility, visibility)
        pts[27] = (0.86, 0.80, 0.0, visibility, visibility)
        pts[28] = (0.86, 0.84, 0.0, visibility, visibility)

    return [
        SimpleNamespace(x=x, y=y, z=z, visibility=vis, presence=pres)
        for i in range(33)
        for (x, y, z, vis, pres) in [pts[i]]
    ]


def _landmarks_to_dicts(raw_lms):
    return [
        {
            "index": float(i),
            "x": lm.x,
            "y": lm.y,
            "z": lm.z,
            "visibility": lm.visibility,
            "presence": lm.presence,
        }
        for i, lm in enumerate(raw_lms)
    ]


def test_missing_pose_model_asset_degrades_gracefully_without_fake_detections(tmp_path):
    missing_model = tmp_path / "does_not_exist.task"
    estimator = PoseEstimator(model_path=str(missing_model))
    assert estimator.model_loaded is False
    assert estimator.status == "model_asset_missing"
    assert estimator.last_error is not None

    engine = SharedVisionEngine(pose_estimator=estimator)
    ctx = FrameContext(
        session_id=1,
        profile_slug="workplace_safety",
        camera_source="synthetic_test",
        is_test_mode=True,
        frames_processed=1,
        fps=10.0,
        include_frame_jpeg=False,
    )
    result = engine.process(_blank_frame(), ctx)
    assert result.person_count == 0
    assert result.detections == []
    assert result.tracks == []
    assert result.activities == {}
    assert result.model_info["model_loaded"] is False
    assert result.model_info["status"] == "model_asset_missing"
    assert result.model_info["is_test_mode"] is True


def test_posture_analyzer_and_activity_classifier_kinematics():
    assert compute_angle_degrees((0.0, 0.0), (0.0, 1.0), (1.0, 1.0)) == 90.0

    classifier = KinematicActivityClassifier()

    for pose_name, expected_label in [
        ("standing", "standing"),
        ("sitting", "sitting"),
        ("waving", "waving"),
        ("bending", "bending"),
    ]:
        lms = _landmarks_to_dicts(_make_landmarks(pose_name))
        posture = analyze_posture(lms, [150, 50, 420, 440], 640, 480)
        pred = classifier.classify(posture, {"center_speed": 0.02, "vertical_hip_velocity": 0.0})
        assert pred.label == expected_label
        assert pred.model_source == "pose_kinematic_rules"
        assert pred.is_fall_candidate is False

    # Lying down with rapid downward hip velocity -> fall-like candidate requiring verification
    lying_lms = _landmarks_to_dicts(_make_landmarks("lying_down"))
    lying_posture = analyze_posture(lying_lms, [120, 340, 560, 430], 640, 480)
    fall_pred = classifier.classify(
        lying_posture, {"center_speed": 0.05, "vertical_hip_velocity": 0.65}
    )
    assert fall_pred.label == "lying_down"
    assert fall_pred.is_fall_candidate is True
    assert fall_pred.requires_verification is True

    # MovementAnalyzer tracks displacement cleanly
    mover = MovementAnalyzer()
    m0 = mover.update(0, {"center_x_norm": 0.3, "center_y_norm": 0.5, "hip_center_y": 0.5}, 1.0)
    m1 = mover.update(0, {"center_x_norm": 0.6, "center_y_norm": 0.5, "hip_center_y": 0.5}, 1.5)
    assert m0["center_speed"] == 0.0
    assert m1["center_speed"] > 0.45


def test_shared_vision_engine_with_mocked_pose_landmarker_and_threshold_filtering(tmp_path):
    estimator = PoseEstimator(model_path=str(tmp_path / "missing.task"), min_detection_confidence=0.5)

    class _MockLandmarker:
        def __init__(self, landmarks_list):
            self._landmarks_list = landmarks_list

        def detect(self, _mp_image):
            return SimpleNamespace(pose_landmarks=self._landmarks_list)

        def close(self):
            pass

    estimator._landmarker = _MockLandmarker([_make_landmarks("waving", visibility=0.88)])
    estimator.model_loaded = True
    estimator.status = "ready"
    estimator.last_error = None

    engine = SharedVisionEngine(pose_estimator=estimator)
    ctx = FrameContext(
        session_id=7,
        profile_slug="classroom_intelligence",
        camera_source="browser_webcam",
        is_test_mode=False,
        frames_processed=1,
        fps=12.0,
        include_frame_jpeg=True,
    )
    res = engine.process(_blank_frame(), ctx)

    assert res.person_count == 1
    assert len(res.detections) == 1
    assert res.detections[0]["label"] == "person"
    assert res.detections[0]["landmarks_count"] == 33
    assert res.detections[0]["activity"] == "waving"
    assert res.tracks[0]["hand_raised"] is True
    assert res.activities == {"waving": 1}
    assert res.model_info["model_loaded"] is True
    assert res.model_info["inference_ms"] >= 0.0
    assert res.annotated_frame is not None

    # Raise threshold above 0.88 -> detection is filtered cleanly
    estimator.min_detection_confidence = 0.95
    filtered = engine.process(_blank_frame(), ctx)
    assert filtered.person_count == 0
    assert filtered.detections == []


def test_inference_exception_never_crashes_stream(isolated_app, tmp_path):
    camera_manager.stop()
    evidence_dir = Path(get_settings().resolved_evidence_dir)
    before_files = set(evidence_dir.rglob("*"))

    class _FailingLandmarker:
        def detect(self, _mp_image):
            raise RuntimeError("Simulated delegate failure")

        def close(self):
            pass

    orig_landmarker = shared_vision_engine.pose_estimator._landmarker
    orig_loaded = shared_vision_engine.pose_estimator.model_loaded
    orig_status = shared_vision_engine.pose_estimator.status

    try:
        shared_vision_engine.pose_estimator._landmarker = _FailingLandmarker()
        shared_vision_engine.pose_estimator.model_loaded = True
        shared_vision_engine.pose_estimator.status = "ready"

        ok, buf = cv2.imencode(".jpg", _blank_frame(320, 240))
        assert ok
        raw_jpeg = buf.tobytes()

        with isolated_app.websocket_connect("/ws/stream") as ws:
            _ = ws.receive_json()
            ws.send_bytes(raw_jpeg)
            telemetry = ws.receive_json()
            assert telemetry["type"] == "frame"
            assert telemetry["frames_processed"] == 1
            assert telemetry["person_count"] == 0
            assert telemetry["detections"] == []
            assert "Simulated delegate failure" in telemetry["model_info"]["last_error"]
    finally:
        shared_vision_engine.pose_estimator._landmarker = orig_landmarker
        shared_vision_engine.pose_estimator.model_loaded = orig_loaded
        shared_vision_engine.pose_estimator.status = orig_status
        camera_manager.stop()

    assert set(evidence_dir.rglob("*")) == before_files


def test_vision_rest_config_and_websocket_telemetry_schema(isolated_app):
    camera_manager.stop()

    status_res = isolated_app.get("/api/vision/status")
    assert status_res.status_code == 200
    status_body = status_res.json()
    assert status_body["backend"] == "mediapipe_tasks_pose_landmarker"
    assert "confidence_threshold" in status_body

    cfg_res = isolated_app.post(
        "/api/vision/config",
        json={"confidence_threshold": 0.65, "presence_threshold": 0.60, "num_poses": 3},
    )
    assert cfg_res.status_code == 200
    cfg_body = cfg_res.json()
    assert cfg_body["confidence_threshold"] == 0.65
    assert cfg_body["presence_threshold"] == 0.60
    assert cfg_body["num_poses"] == 3

    class _MockSittingLandmarker:
        def detect(self, _mp_image):
            return SimpleNamespace(pose_landmarks=[_make_landmarks("sitting", visibility=0.90)])

        def close(self):
            pass

    orig_landmarker = shared_vision_engine.pose_estimator._landmarker
    orig_loaded = shared_vision_engine.pose_estimator.model_loaded
    orig_status = shared_vision_engine.pose_estimator.status

    try:
        shared_vision_engine.pose_estimator._landmarker = _MockSittingLandmarker()
        shared_vision_engine.pose_estimator.model_loaded = True
        shared_vision_engine.pose_estimator.status = "ready"

        ok, buf = cv2.imencode(".jpg", _blank_frame(320, 240))
        assert ok

        with isolated_app.websocket_connect("/ws/stream") as ws:
            _ = ws.receive_json()
            ws.send_bytes(buf.tobytes())
            telemetry = ws.receive_json()
            assert telemetry["type"] == "frame"
            assert telemetry["person_count"] == 1
            assert telemetry["detections"][0]["activity"] == "sitting"
            assert telemetry["activities"] == {"sitting": 1}
            assert telemetry["model_info"]["model_loaded"] is True
            assert telemetry["model_info"]["confidence_threshold"] == 0.65
    finally:
        shared_vision_engine.pose_estimator._landmarker = orig_landmarker
        shared_vision_engine.pose_estimator.model_loaded = orig_loaded
        shared_vision_engine.pose_estimator.status = orig_status
        shared_vision_engine.configure(confidence_threshold=0.40, presence_threshold=0.40, num_poses=4)
        camera_manager.stop()
