"""Shared Computer Vision Engine coordinating PoseLandmarker, tracking, and behaviour analysis."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List, Optional

import cv2
import numpy as np

from app.activity.behaviour import BehaviourAnalysisEngine
from app.activity.foundation import BaseActivityClassifier, KinematicActivityClassifier
from app.detection.pose_estimator import PoseEstimator, draw_pose_overlays
from app.detection.posture_analyzer import analyze_posture
from app.detection.tracker import MultiPersonTracker
from app.vision.performance import (
    PerformanceMonitor,
    performance_monitor as default_performance_monitor,
    resize_for_inference,
)
from app.vision.pipeline import FrameContext, VisionResult

logger = logging.getLogger(__name__)


def draw_restricted_zone_overlay(
    frame_bgr: np.ndarray,
    polygon: List[List[float]],
    has_breach: bool,
) -> np.ndarray:
    """Draw configured restricted polygon boundary onto an in-memory frame copy."""
    if len(polygon) < 3:
        return frame_bgr
    canvas = frame_bgr.copy()
    h, w = canvas.shape[:2]
    pts = np.array(
        [[int(round(p[0] * w)), int(round(p[1] * h))] for p in polygon],
        dtype=np.int32,
    ).reshape((-1, 1, 2))
    color = (72, 92, 244) if has_breach else (59, 179, 245)
    cv2.polylines(canvas, [pts], isClosed=True, color=color, thickness=2, lineType=cv2.LINE_AA)
    return canvas


class SharedVisionEngine:
    """Unified CV inference engine shared across all camera sources and profiles."""

    def __init__(
        self,
        pose_estimator: Optional[PoseEstimator] = None,
        activity_classifier: Optional[BaseActivityClassifier] = None,
        tracker: Optional[MultiPersonTracker] = None,
        behaviour_engine: Optional[BehaviourAnalysisEngine] = None,
        performance_monitor: Optional[PerformanceMonitor] = None,
    ) -> None:
        self._lock = threading.RLock()
        self.pose_estimator = pose_estimator or PoseEstimator()
        self.tracker = tracker or MultiPersonTracker()
        self.behaviour_engine = behaviour_engine or BehaviourAnalysisEngine()
        self.activity_classifier: BaseActivityClassifier = (
            activity_classifier or KinematicActivityClassifier()
        )
        self.performance_monitor = performance_monitor or default_performance_monitor
        self._last_inference_ms: float = 0.0
        self._ema_inference_ms: float = 0.0
        self._frames_analyzed: int = 0
        self._last_error: Optional[str] = None

    def get_status(self) -> Dict[str, Any]:
        """Return model readiness, thresholds, latency metrics, and explicit limitations."""
        with self._lock:
            ema_ms = self._ema_inference_ms
            inf_fps = round(1000.0 / ema_ms, 2) if ema_ms > 0.0 else 0.0
            return {
                "backend": "mediapipe_tasks_pose_landmarker",
                "model_loaded": self.pose_estimator.model_loaded,
                "status": self.pose_estimator.status,
                "model_path": str(self.pose_estimator.model_path),
                "confidence_threshold": self.pose_estimator.min_detection_confidence,
                "presence_threshold": self.pose_estimator.min_presence_confidence,
                "tracking_threshold": self.pose_estimator.min_tracking_confidence,
                "num_poses": self.pose_estimator.num_poses,
                "inference_ms": round(self._last_inference_ms, 2),
                "avg_inference_ms": round(ema_ms, 2),
                "inference_fps": inf_fps,
                "frames_analyzed": self._frames_analyzed,
                "activity_model_source": "pose_kinematic_rules",
                "last_error": self._last_error or self.pose_estimator.last_error,
            }

    def configure(
        self,
        confidence_threshold: Optional[float] = None,
        presence_threshold: Optional[float] = None,
        tracking_threshold: Optional[float] = None,
        num_poses: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Reconfigure detection thresholds dynamically at runtime."""
        with self._lock:
            self.pose_estimator.reconfigure(
                min_detection_confidence=confidence_threshold,
                min_presence_confidence=presence_threshold,
                min_tracking_confidence=tracking_threshold,
                num_poses=num_poses,
            )
            return self.get_status()

    def close(self) -> None:
        """Release CV model resources and reset transient tracking state safely."""
        with self._lock:
            self.pose_estimator.close()
            self.tracker.reset()
            self.behaviour_engine.reset_state()

    def process(self, frame_bgr: np.ndarray, ctx: FrameContext) -> VisionResult:
        """Analyze a video frame in memory with pose, tracking, and temporal behaviour analysis."""
        return self.process_with_tracker(frame_bgr, ctx, tracker=self.tracker)

    def process_with_tracker(
        self,
        frame_bgr: np.ndarray,
        ctx: FrameContext,
        tracker: Optional[MultiPersonTracker] = None,
    ) -> VisionResult:
        """Analyze a frame using the supplied spatial tracker (isolating multi-camera state)."""
        start = time.perf_counter()
        h, w = frame_bgr.shape[:2]
        active_tracker = tracker or self.tracker
        camera_id = ctx.camera_id or f"{ctx.camera_source}:{ctx.device_index}"
        decision = self.performance_monitor.begin_frame(camera_id=camera_id)

        if not decision.should_run:
            annotated = frame_bgr
            beh_cfg = self.behaviour_engine.get_config()
            with self._lock:
                model_info = self.get_status()
            model_info["is_test_mode"] = ctx.is_test_mode
            model_info["inference_status"] = decision.reason
            return VisionResult(
                annotated_frame=annotated,
                person_count=0,
                detections=[],
                tracks=[],
                activities={},
                profile_insights={
                    "profile_slug": ctx.profile_slug,
                    "inference_status": decision.reason,
                    "fall_candidates": 0,
                    "hands_raised": 0,
                    "loitering_count": 0,
                    "zone_breach_count": 0,
                    "anomalous_count": 0,
                    "highest_risk_level": "NONE",
                    "behaviour_events": [],
                    "alerts": [],
                    "recent_incidents": self.behaviour_engine.get_recent_events(limit=10),
                    "restricted_zone_enabled": beh_cfg["restricted_zone_enabled"],
                    "restricted_zone_polygon": beh_cfg["restricted_zone_polygon"],
                },
                model_info=model_info,
            )

        detections: List[Dict[str, Any]] = []
        tracks: List[Dict[str, Any]] = []
        activity_counts: Dict[str, int] = {}
        overlay_meta: List[Dict[str, Any]] = []
        emitted_dicts: List[Dict[str, Any]] = []
        inference_status = "completed"
        had_error = False

        try:
            infer_frame, scale = resize_for_inference(
                frame_bgr,
                self.performance_monitor.max_processing_width,
                self.performance_monitor.max_processing_height,
            )
            batch = self.pose_estimator.estimate(infer_frame)
            now_ts = ctx.timestamp_s if ctx.timestamp_s is not None else time.perf_counter()

            observations: List[Dict[str, Any]] = []
            postures_temp: List[Dict[str, Any]] = []
            for pose in batch.poses:
                if scale < 1.0:
                    pose.bbox = [int(round(coord / scale)) for coord in pose.bbox]
                posture = analyze_posture(pose.landmarks, pose.bbox, w, h)
                postures_temp.append(posture)
                observations.append(
                    {
                        "bbox": pose.bbox,
                        "confidence": pose.confidence,
                        "center_norm": (
                            float(posture["center_x_norm"]),
                            float(posture["center_y_norm"]),
                        ),
                        "hip_y": float(posture["hip_center_y"]),
                        "torso_tilt_deg": float(posture["torso_tilt_deg"]),
                        "activity": "standing",
                        "pose": pose,
                        "posture": posture,
                    }
                )

            tracked_states = active_tracker.update(observations, now_ts=now_ts)
            postures_by_track: Dict[int, Dict[str, Any]] = {}

            for obs, tr in zip(observations, tracked_states):
                posture = obs["posture"]
                postures_by_track[tr.track_id] = posture
                movement = {
                    "center_speed": tr.speed,
                    "vertical_hip_velocity": tr.vertical_hip_velocity,
                }
                pred = self.activity_classifier.classify(posture, movement)
                if tr.history:
                    tr.history[-1].activity = pred.label
                obs["prediction"] = pred

            emitted_events, track_annotations = self.behaviour_engine.evaluate(
                tracks=tracked_states,
                postures_by_track=postures_by_track,
                now_ts=now_ts,
                session_id=ctx.session_id,
                profile_slug=ctx.profile_slug,
                camera_id=camera_id,
                frame_bgr=frame_bgr,
            )
            emitted_dicts = [ev.to_dict() for ev in emitted_events]

            for obs, tr in zip(observations, tracked_states):
                pose = obs["pose"]
                posture = obs["posture"]
                pred = obs["prediction"]
                beh = track_annotations.get(tr.track_id, {})

                is_fall_candidate = bool(beh.get("is_fall_candidate", pred.is_fall_candidate))
                activity_counts[pred.label] = activity_counts.get(pred.label, 0) + 1

                detections.append(
                    {
                        "label": "person",
                        "confidence": pose.confidence,
                        "bbox": pose.bbox,
                        "track_id": tr.track_id,
                        "category": "pose_subject",
                        "activity": pred.label,
                        "activity_confidence": pred.confidence,
                        "landmarks_count": len(pose.landmarks),
                    }
                )

                tracks.append(
                    {
                        "track_id": tr.track_id,
                        "bbox": pose.bbox,
                        "confidence": pose.confidence,
                        "velocity": [tr.velocity[0], tr.velocity[1]],
                        "speed": tr.speed,
                        "dwell_seconds": tr.dwell_seconds,
                        "activity": pred.label,
                        "activity_confidence": pred.confidence,
                        "is_fall_candidate": is_fall_candidate,
                        "requires_verification": bool(is_fall_candidate or beh.get("is_anomalous")),
                        "is_anomalous": bool(beh.get("is_anomalous", False)),
                        "is_loitering": bool(beh.get("is_loitering", False)),
                        "in_restricted_zone": bool(beh.get("in_restricted_zone", False)),
                        "risk_level": beh.get("risk_level", "LOW"),
                        "hand_raised": posture["hand_raised"],
                        "posture_metrics": posture,
                        "landmarks": pose.landmarks,
                        "activity_reasons": pred.reasons,
                        "model_source": pred.model_source,
                    }
                )
                overlay_meta.append(
                    {
                        "activity": pred.label,
                        "is_fall_candidate": is_fall_candidate,
                    }
                )

            annotated = frame_bgr
            if ctx.include_frame_jpeg:
                if batch.poses:
                    annotated = draw_pose_overlays(annotated, batch.poses, overlay_meta)
                beh_cfg = self.behaviour_engine.get_config()
                if beh_cfg["restricted_zone_enabled"]:
                    has_breach = any(t.get("in_restricted_zone") for t in tracks)
                    annotated = draw_restricted_zone_overlay(
                        annotated,
                        beh_cfg["restricted_zone_polygon"],
                        has_breach=has_breach,
                    )

            inference_error = batch.error
            if batch.error:
                if self.pose_estimator.status == "model_asset_missing" and not batch.poses:
                    inference_status = "degraded_no_model"
                else:
                    inference_status = "failed"
                    had_error = True
            elif not self.pose_estimator.model_loaded and not batch.poses:
                inference_status = "degraded_no_model"

        except Exception as exc:
            logger.warning("SharedVisionEngine frame failure (stream preserved): %s", exc)
            annotated = frame_bgr
            inference_error = f"Vision processing error: {exc}"
            inference_status = "failed"
            had_error = True
        finally:
            self.performance_monitor.release_slot()

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        should_recover = self.performance_monitor.record_result(
            camera_id=camera_id,
            elapsed_ms=elapsed_ms,
            had_error=had_error,
        )
        if should_recover:
            logger.warning(
                "Triggering PoseLandmarker lifecycle recovery after repeated errors on %s",
                camera_id,
            )
            try:
                self.pose_estimator.reload()
            except Exception as rec_exc:
                logger.warning("PoseLandmarker recovery attempt failed: %s", rec_exc)

        with self._lock:
            self._last_inference_ms = elapsed_ms
            self._ema_inference_ms = (
                elapsed_ms if self._ema_inference_ms == 0.0 else (0.8 * self._ema_inference_ms + 0.2 * elapsed_ms)
            )
            self._frames_analyzed += 1
            self._last_error = inference_error
            model_info = self.get_status()

        model_info["is_test_mode"] = ctx.is_test_mode
        model_info["inference_status"] = inference_status
        beh_cfg = self.behaviour_engine.get_config()

        risk_rank = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}
        highest_risk = "NONE"
        for t in tracks:
            r = str(t.get("risk_level", "LOW"))
            if highest_risk == "NONE" or risk_rank.get(r, 0) > risk_rank.get(highest_risk, 0):
                highest_risk = r
        for ev in emitted_dicts:
            r = str(ev.get("risk_level", "LOW"))
            if highest_risk == "NONE" or risk_rank.get(r, 0) > risk_rank.get(highest_risk, 0):
                highest_risk = r

        return VisionResult(
            annotated_frame=annotated,
            person_count=len(tracks),
            detections=detections,
            tracks=tracks,
            activities=activity_counts,
            profile_insights={
                "profile_slug": ctx.profile_slug,
                "inference_status": inference_status,
                "fall_candidates": sum(1 for t in tracks if t.get("is_fall_candidate")),
                "hands_raised": sum(1 for t in tracks if t.get("hand_raised")),
                "loitering_count": sum(1 for t in tracks if t.get("is_loitering")),
                "zone_breach_count": sum(1 for t in tracks if t.get("in_restricted_zone")),
                "anomalous_count": sum(1 for t in tracks if t.get("is_anomalous")),
                "highest_risk_level": highest_risk,
                "behaviour_events": emitted_dicts,
                "alerts": [
                    ev["metadata"]["dispatched_alert"]
                    for ev in emitted_dicts
                    if isinstance(ev.get("metadata"), dict) and "dispatched_alert" in ev["metadata"]
                ],
                "recent_incidents": self.behaviour_engine.get_recent_events(limit=10),
                "restricted_zone_enabled": beh_cfg["restricted_zone_enabled"],
                "restricted_zone_polygon": beh_cfg["restricted_zone_polygon"],
            },
            model_info=model_info,
        )


shared_vision_engine = SharedVisionEngine()
