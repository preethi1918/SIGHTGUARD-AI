"""Unit and integration tests for Commit 4 temporal behaviour & anomaly detection."""

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from app.activity.behaviour import BehaviourAnalysisEngine, BehaviourConfig, point_in_polygon
from app.core.config import get_settings
import app.database.session as db_session
from app.database.models import DetectionEvent, SafetyIncident
from app.detection.pose_estimator import PoseEstimator
from app.detection.tracker import MultiPersonTracker
from app.vision.camera import camera_manager
from app.vision.pipeline import FrameContext
from app.vision.shared_engine import SharedVisionEngine, shared_vision_engine


def _blank_frame(w: int = 640, h: int = 480) -> np.ndarray:
    return np.zeros((h, w, 3), dtype=np.uint8)


def _pose_landmarks(cx: float = 0.5, hip_y: float = 0.52, horizontal: bool = False, vis: float = 0.92):
    pts = {i: (cx, hip_y, 0.0, vis, vis) for i in range(33)}
    if horizontal:
        pts[0] = (cx - 0.25, hip_y - 0.02, 0.0, vis, vis)
        pts[11] = (cx - 0.16, hip_y - 0.02, 0.0, vis, vis)
        pts[12] = (cx - 0.16, hip_y + 0.02, 0.0, vis, vis)
        pts[23] = (cx + 0.06, hip_y, 0.0, vis, vis)
        pts[24] = (cx + 0.06, hip_y + 0.03, 0.0, vis, vis)
        pts[25] = (cx + 0.20, hip_y, 0.0, vis, vis)
        pts[26] = (cx + 0.20, hip_y + 0.03, 0.0, vis, vis)
        pts[27] = (cx + 0.30, hip_y, 0.0, vis, vis)
        pts[28] = (cx + 0.30, hip_y + 0.03, 0.0, vis, vis)
    else:
        pts[0] = (cx, hip_y - 0.36, 0.0, vis, vis)
        pts[11] = (cx - 0.06, hip_y - 0.25, 0.0, vis, vis)
        pts[12] = (cx + 0.06, hip_y - 0.25, 0.0, vis, vis)
        pts[23] = (cx - 0.04, hip_y, 0.0, vis, vis)
        pts[24] = (cx + 0.04, hip_y, 0.0, vis, vis)
        pts[25] = (cx - 0.04, min(0.95, hip_y + 0.20), 0.0, vis, vis)
        pts[26] = (cx + 0.04, min(0.95, hip_y + 0.20), 0.0, vis, vis)
        pts[27] = (cx - 0.04, min(0.98, hip_y + 0.38), 0.0, vis, vis)
        pts[28] = (cx + 0.04, min(0.98, hip_y + 0.38), 0.0, vis, vis)

    return [
        SimpleNamespace(x=x, y=y, z=z, visibility=v, presence=p)
        for i in range(33)
        for (x, y, z, v, p) in [pts[i]]
    ]


def test_point_in_polygon_and_tracker_persistence():
    poly = [[0.5, 0.2], [0.9, 0.2], [0.9, 0.8], [0.5, 0.8]]
    assert point_in_polygon(0.7, 0.5, poly) is True
    assert point_in_polygon(0.2, 0.5, poly) is False

    tracker = MultiPersonTracker(max_missed_frames=2)
    t1 = tracker.update(
        [{"bbox": [100, 100, 200, 350], "confidence": 0.9, "center_norm": (0.23, 0.47)}],
        now_ts=1.0,
    )
    assert len(t1) == 1
    tid = t1[0].track_id

    t2 = tracker.update(
        [{"bbox": [112, 102, 212, 352], "confidence": 0.91, "center_norm": (0.25, 0.47)}],
        now_ts=1.5,
    )
    assert t2[0].track_id == tid
    assert t2[0].dwell_seconds == 0.5
    assert t2[0].frames_seen == 2

    # Missing for > max_missed_frames prunes track cleanly
    tracker.update([], now_ts=2.0)
    tracker.update([], now_ts=2.5)
    tracker.update([], now_ts=3.0)
    assert tracker.active_tracks() == []


def test_fall_candidate_multi_frame_verification_and_cooldown(isolated_app, tmp_path):
    estimator = PoseEstimator(model_path=str(tmp_path / "missing.task"))

    class _SequenceLandmarker:
        def __init__(self, seq):
            self.seq = seq
            self.idx = 0

        def detect(self, _mp_image):
            item = self.seq[min(self.idx, len(self.seq) - 1)]
            self.idx += 1
            return SimpleNamespace(pose_landmarks=item)

        def close(self):
            pass

    # Frame 1-2: upright, Frame 3: single glitch horizontal (should NOT trigger!),
    # Frame 4: upright again, Frame 5-8: rapid hip drop + sustained horizontal collapse -> triggers!
    seq = [
        [_pose_landmarks(cx=0.3, hip_y=0.48, horizontal=False)],
        [_pose_landmarks(cx=0.3, hip_y=0.50, horizontal=False)],
        [_pose_landmarks(cx=0.3, hip_y=0.78, horizontal=True)],  # isolated 1-frame spike
        [_pose_landmarks(cx=0.3, hip_y=0.50, horizontal=False)],  # reset streak
        [_pose_landmarks(cx=0.3, hip_y=0.76, horizontal=True)],
        [_pose_landmarks(cx=0.3, hip_y=0.79, horizontal=True)],
        [_pose_landmarks(cx=0.3, hip_y=0.80, horizontal=True)],
        [_pose_landmarks(cx=0.3, hip_y=0.80, horizontal=True)],
        [_pose_landmarks(cx=0.3, hip_y=0.80, horizontal=True)],
    ]
    estimator._landmarker = _SequenceLandmarker(seq)
    estimator.model_loaded = True
    estimator.status = "ready"

    cfg = BehaviourConfig(
        restricted_zone_enabled=False,
        loitering_detection_enabled=False,
        unusual_movement_enabled=False,
        min_consecutive_frames=3,
        cooldown_seconds=30.0,
    )
    engine = SharedVisionEngine(
        pose_estimator=estimator,
        behaviour_engine=BehaviourAnalysisEngine(config=cfg),
    )

    timestamps = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6]
    emitted_all = []
    for idx, ts in enumerate(timestamps):
        ctx = FrameContext(
            session_id=None,
            profile_slug="workplace_safety",
            camera_source="browser_webcam",
            is_test_mode=False,
            frames_processed=idx + 1,
            fps=5.0,
            include_frame_jpeg=False,
            timestamp_s=ts,
        )
        res = engine.process(_blank_frame(), ctx)
        if idx < 6:
            assert res.profile_insights["behaviour_events"] == []
        emitted_all.extend(res.profile_insights["behaviour_events"])

    # Exactly 1 verified fall-like candidate emitted despite 5 sustained horizontal frames (cooldown!)
    assert len(emitted_all) == 1
    ev = emitted_all[0]
    assert ev["event_type"] == "fall_like_candidate"
    assert ev["risk_level"] == "HIGH"
    assert ev["is_candidate"] is True
    assert ev["requires_verification"] is True
    assert ev["consecutive_frames"] >= 3

    with db_session.SessionLocal() as db:
        incidents = db.query(SafetyIncident).all()
        events = db.query(DetectionEvent).all()
        assert len(incidents) == 1
        assert len(events) == 1
        assert incidents[0].requires_verification is True


def test_loitering_restricted_zone_and_unusual_movement(isolated_app, tmp_path):
    estimator = PoseEstimator(model_path=str(tmp_path / "missing.task"))

    class _ZoneLoiterLandmarker:
        def __init__(self, seq):
            self.seq = seq
            self.idx = 0

        def detect(self, _mp_image):
            item = self.seq[min(self.idx, len(self.seq) - 1)]
            self.idx += 1
            return SimpleNamespace(pose_landmarks=item)

        def close(self):
            pass

    # Subject stays inside restricted polygon [0.60..0.95, 0.15..0.92] across 0s..3s,
    # then exhibits erratic rapid jumps
    seq = [
        [_pose_landmarks(cx=0.75, hip_y=0.52, horizontal=False)],
        [_pose_landmarks(cx=0.76, hip_y=0.52, horizontal=False)],
        [_pose_landmarks(cx=0.75, hip_y=0.52, horizontal=False)],
        [_pose_landmarks(cx=0.76, hip_y=0.52, horizontal=False)],
        [_pose_landmarks(cx=0.88, hip_y=0.52, horizontal=False)],
        [_pose_landmarks(cx=0.68, hip_y=0.52, horizontal=False)],
        [_pose_landmarks(cx=0.89, hip_y=0.52, horizontal=False)],
        [_pose_landmarks(cx=0.66, hip_y=0.52, horizontal=False)],
    ]
    estimator._landmarker = _ZoneLoiterLandmarker(seq)
    estimator.model_loaded = True
    estimator.status = "ready"

    cfg = BehaviourConfig(
        fall_detection_enabled=False,
        restricted_zone_enabled=True,
        restricted_zone_polygon=[[0.60, 0.15], [0.95, 0.15], [0.95, 0.92], [0.60, 0.92]],
        loitering_detection_enabled=True,
        loitering_duration_seconds=2.0,
        unusual_movement_enabled=True,
        unusual_speed_threshold=0.35,
        min_consecutive_frames=3,
        cooldown_seconds=20.0,
    )
    engine = SharedVisionEngine(
        pose_estimator=estimator,
        behaviour_engine=BehaviourAnalysisEngine(config=cfg),
    )

    timestamps = [0.0, 0.5, 1.5, 2.5, 2.7, 2.9, 3.1, 3.3]
    types_emitted = set()
    for idx, ts in enumerate(timestamps):
        ctx = FrameContext(
            session_id=None,
            profile_slug="workplace_safety",
            camera_source="browser_webcam",
            is_test_mode=False,
            frames_processed=idx + 1,
            fps=5.0,
            include_frame_jpeg=True,
            timestamp_s=ts,
        )
        res = engine.process(_blank_frame(), ctx)
        for ev in res.profile_insights["behaviour_events"]:
            types_emitted.add(ev["event_type"])

    assert "restricted_zone_breach" in types_emitted
    assert "loitering_detected" in types_emitted
    assert "unusual_movement" in types_emitted


def test_behaviour_rest_config_incident_lifecycle_and_privacy(isolated_app, tmp_path):
    camera_manager.stop()
    evidence_dir = Path(get_settings().resolved_evidence_dir)
    before_files = set(evidence_dir.rglob("*"))

    # Get & update config
    cfg_get = isolated_app.get("/api/behaviour/config")
    assert cfg_get.status_code == 200
    assert len(cfg_get.json()["restricted_zone_polygon"]) >= 3

    bad_poly = isolated_app.post(
        "/api/behaviour/config",
        json={"restricted_zone_polygon": [[1.5, 0.1], [0.2, 0.2], [0.3, 0.3]]},
    )
    assert bad_poly.status_code == 422

    cfg_post = isolated_app.post(
        "/api/behaviour/config",
        json={
            "loitering_duration_seconds": 3.0,
            "min_consecutive_frames": 2,
            "restricted_zone_polygon": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]],
        },
    )
    assert cfg_post.status_code == 200
    assert cfg_post.json()["loitering_duration_seconds"] == 3.0
    assert cfg_post.json()["min_consecutive_frames"] == 2

    # Stream mocked pose inside polygon via WebSocket to verify live incident generation
    class _BreachLandmarker:
        def detect(self, _mp_image):
            return SimpleNamespace(pose_landmarks=[_pose_landmarks(cx=0.5, hip_y=0.5, horizontal=False)])

        def close(self):
            pass

    orig_landmarker = shared_vision_engine.pose_estimator._landmarker
    orig_loaded = shared_vision_engine.pose_estimator.model_loaded
    orig_status = shared_vision_engine.pose_estimator.status

    try:
        shared_vision_engine.tracker.reset()
        shared_vision_engine.behaviour_engine.reset_state()
        shared_vision_engine.pose_estimator._landmarker = _BreachLandmarker()
        shared_vision_engine.pose_estimator.model_loaded = True
        shared_vision_engine.pose_estimator.status = "ready"

        ok, buf = cv2.imencode(".jpg", _blank_frame(320, 240))
        assert ok
        raw_jpeg = buf.tobytes()

        with isolated_app.websocket_connect("/ws/stream") as ws:
            _ = ws.receive_json()
            ws.send_bytes(raw_jpeg)
            t1 = ws.receive_json()
            assert t1["profile_insights"]["behaviour_events"] == []

            ws.send_bytes(raw_jpeg)
            t2 = ws.receive_json()
            events = t2["profile_insights"]["behaviour_events"]
            assert len(events) >= 1
            assert events[0]["event_type"] == "restricted_zone_breach"
            assert events[0]["risk_level"] in ("LOW", "MEDIUM", "HIGH")

        incidents_res = isolated_app.get("/api/behaviour/incidents")
        assert incidents_res.status_code == 200
        inc_list = incidents_res.json()
        assert len(inc_list) >= 1
        inc_id = inc_list[0]["id"]
        assert inc_list[0]["status"] == "open"

        ack_res = isolated_app.post(
            f"/api/behaviour/incidents/{inc_id}/acknowledge",
            json={"acknowledged_by": "supervisor"},
        )
        assert ack_res.status_code == 200
        assert ack_res.json()["status"] == "acknowledged"
        assert ack_res.json()["acknowledged_by"] == "supervisor"

        res_res = isolated_app.post(f"/api/behaviour/incidents/{inc_id}/resolve")
        assert res_res.status_code == 200
        assert res_res.json()["status"] == "resolved"
        assert res_res.json()["resolved_at"] is not None
    finally:
        shared_vision_engine.pose_estimator._landmarker = orig_landmarker
        shared_vision_engine.pose_estimator.model_loaded = orig_loaded
        shared_vision_engine.pose_estimator.status = orig_status
        shared_vision_engine.tracker.reset()
        shared_vision_engine.behaviour_engine.reset_state()
        shared_vision_engine.behaviour_engine.update_config(BehaviourConfig().to_dict())
        camera_manager.stop()

    assert set(evidence_dir.rglob("*")) == before_files
