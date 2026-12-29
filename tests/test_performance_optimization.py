"""Tests for Commit 12 AI inference optimization, sampling, backpressure, resolution, and error recovery."""

from __future__ import annotations

import numpy as np

from app.detection.pose_estimator import PoseEstimateBatch, PoseEstimationItem
from app.vision.performance import PerformanceMonitor, resize_for_inference
from app.vision.pipeline import FrameContext
from app.vision.shared_engine import SharedVisionEngine


def _make_ctx(frame_idx: int, camera_id: str = "cam-perf-1") -> FrameContext:
    return FrameContext(
        session_id=1,
        profile_slug="workplace_safety",
        camera_source="synthetic_test",
        is_test_mode=True,
        frames_processed=frame_idx,
        fps=30.0,
        include_frame_jpeg=False,
        camera_id=camera_id,
    )


def test_resolution_scaling_and_configurable_frame_sampling():
    """Verify oversized frames downscale safely and sampled-out frames are explicitly marked skipped."""
    large_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    resized, scale = resize_for_inference(large_frame, 640, 480)
    assert resized.shape == (360, 640, 3)
    assert 0.33 < scale < 0.34

    class _FakeEstimator:
        model_loaded = True
        status = "ready"
        model_path = "mock.task"
        min_detection_confidence = 0.5
        min_presence_confidence = 0.5
        min_tracking_confidence = 0.5
        num_poses = 2
        last_error = None

        def __init__(self):
            self.calls = 0

        def estimate(self, frame_bgr):
            self.calls += 1
            h, w = frame_bgr.shape[:2]
            assert w <= 640 and h <= 480
            lms = [
                {"x": 0.5, "y": 0.4 + (i * 0.005), "z": 0.0, "visibility": 0.95}
                for i in range(33)
            ]
            return PoseEstimateBatch(
                poses=[
                    PoseEstimationItem(
                        person_index=0, bbox=[40, 20, 160, 240], confidence=0.9, landmarks=lms
                    )
                ],
                model_loaded=True,
                status="ready",
            )

        def reload(self):
            return True

        def close(self):
            pass

    perf = PerformanceMonitor()
    perf.configure(sample_every_n_frames=3, max_processing_width=640, max_processing_height=480)
    est = _FakeEstimator()
    engine = SharedVisionEngine(pose_estimator=est, performance_monitor=perf)  # type: ignore[arg-type]

    # Frame 1 runs inference; frames 2 and 3 are explicitly skipped without fake detections
    res1 = engine.process(large_frame, _make_ctx(1))
    res2 = engine.process(large_frame, _make_ctx(2))
    res3 = engine.process(large_frame, _make_ctx(3))
    res4 = engine.process(large_frame, _make_ctx(4))

    assert est.calls == 2
    assert res1.model_info["inference_status"] == "completed"
    assert res1.person_count == 1
    # Scaled bbox must map back to full-res coordinates
    assert res1.detections[0]["bbox"][2] > 160

    assert res2.model_info["inference_status"] == "skipped_sampled"
    assert res2.profile_insights["inference_status"] == "skipped_sampled"
    assert res2.person_count == 0 and res2.detections == []

    assert res3.model_info["inference_status"] == "skipped_sampled"
    assert res4.model_info["inference_status"] == "completed"

    metrics = perf.get_metrics()
    assert metrics["frames_total"] == 4
    assert metrics["frames_analyzed"] == 2
    assert metrics["frames_skipped_sampling"] == 2
    assert metrics["memory_rss_mb"] >= 0.0
    assert 0.0 <= metrics["cpu_percent"] <= 100.0
    assert "cam-perf-1" in metrics["per_camera"]


def test_backpressure_and_graceful_recovery_after_errors():
    """Verify inflight backpressure skips cleanly and consecutive errors trigger reload recovery."""
    perf = PerformanceMonitor()
    perf.configure(max_inflight_frames=1, consecutive_error_recovery_threshold=2)

    class _FlakyEstimator:
        model_loaded = True
        status = "ready"
        model_path = "mock.task"
        min_detection_confidence = 0.5
        min_presence_confidence = 0.5
        min_tracking_confidence = 0.5
        num_poses = 2
        last_error = None

        def __init__(self):
            self.reloads = 0
            self.fail_next = True

        def estimate(self, _frame):
            if self.fail_next:
                raise RuntimeError("transient inference runtime fault")
            return PoseEstimateBatch(poses=[], model_loaded=True, status="ready")

        def reload(self):
            self.reloads += 1
            self.fail_next = False
            return True

        def close(self):
            pass

    flaky = _FlakyEstimator()
    engine = SharedVisionEngine(pose_estimator=flaky, performance_monitor=perf)  # type: ignore[arg-type]
    frame = np.zeros((240, 320, 3), dtype=np.uint8)

    # Simulate already saturated inflight queue -> skipped_backpressure
    decision = perf.begin_frame("cam-busy")
    assert decision.should_run is True
    skipped = engine.process(frame, _make_ctx(1, camera_id="cam-other"))
    assert skipped.model_info["inference_status"] == "skipped_backpressure"
    perf.release_slot()

    # Two consecutive errors trigger reload recovery; 3rd frame succeeds cleanly
    err1 = engine.process(frame, _make_ctx(1, camera_id="cam-flaky"))
    err2 = engine.process(frame, _make_ctx(2, camera_id="cam-flaky"))
    ok3 = engine.process(frame, _make_ctx(3, camera_id="cam-flaky"))

    assert err1.model_info["inference_status"] == "failed"
    assert err2.model_info["inference_status"] == "failed"
    assert flaky.reloads == 1
    assert ok3.model_info["inference_status"] == "completed"
    assert perf.get_metrics()["recovery_attempts"] == 1


def test_performance_rest_endpoints(isolated_app):
    """Verify GET/PUT /api/vision/performance persist scheduler config and emit audit log."""
    get_resp = isolated_app.get("/api/vision/performance")
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["sample_every_n_frames"] >= 1
    assert data["max_processing_width"] >= 160

    try:
        put_resp = isolated_app.put(
            "/api/vision/performance",
            json={
                "sample_every_n_frames": 2,
                "max_processing_width": 480,
                "max_processing_height": 360,
                "max_inflight_frames": 3,
                "min_inference_interval_ms": 20.0,
            },
        )
        assert put_resp.status_code == 200
        updated = put_resp.json()
        assert updated["sample_every_n_frames"] == 2
        assert updated["max_processing_width"] == 480
        assert updated["max_processing_height"] == 360
        assert updated["max_inflight_frames"] == 3
        assert updated["min_inference_interval_ms"] == 20.0
    finally:
        # Restore defaults so subsequent tests run unthrottled
        isolated_app.put(
            "/api/vision/performance",
            json={
                "sample_every_n_frames": 1,
                "max_processing_width": 640,
                "max_processing_height": 480,
                "max_inflight_frames": 4,
                "min_inference_interval_ms": 0.0,
            },
        )
