"""Shared Computer Vision Engine coordinating PoseLandmarker, posture analysis, and activities."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List, Optional

import numpy as np

from app.activity.foundation import BaseActivityClassifier, KinematicActivityClassifier
from app.detection.pose_estimator import PoseEstimator, draw_pose_overlays
from app.detection.posture_analyzer import MovementAnalyzer, analyze_posture
from app.vision.pipeline import FrameContext, VisionResult

logger = logging.getLogger(__name__)


class SharedVisionEngine:
    """Unified CV inference engine shared across all camera sources and profiles."""

    def __init__(
        self,
        pose_estimator: Optional[PoseEstimator] = None,
        activity_classifier: Optional[BaseActivityClassifier] = None,
    ) -> None:
        self._lock = threading.RLock()
        self.pose_estimator = pose_estimator or PoseEstimator()
        self.movement_analyzer = MovementAnalyzer()
        self.activity_classifier: BaseActivityClassifier = (
            activity_classifier or KinematicActivityClassifier()
        )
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
        """Release CV model resources safely."""
        with self._lock:
            self.pose_estimator.close()
            self.movement_analyzer.reset()

    def process(self, frame_bgr: np.ndarray, ctx: FrameContext) -> VisionResult:
        """Analyze a video frame in memory without persisting video or fabricating detections."""
        start = time.perf_counter()
        h, w = frame_bgr.shape[:2]

        detections: List[Dict[str, Any]] = []
        tracks: List[Dict[str, Any]] = []
        activity_counts: Dict[str, int] = {}
        overlay_meta: List[Dict[str, Any]] = []

        try:
            batch = self.pose_estimator.estimate(frame_bgr)
            now_ts = time.perf_counter()

            for pose in batch.poses:
                posture = analyze_posture(pose.landmarks, pose.bbox, w, h)
                movement = self.movement_analyzer.update(pose.person_index, posture, now_ts)
                pred = self.activity_classifier.classify(posture, movement)

                activity_counts[pred.label] = activity_counts.get(pred.label, 0) + 1

                detections.append(
                    {
                        "label": "person",
                        "confidence": pose.confidence,
                        "bbox": pose.bbox,
                        "track_id": pose.person_index + 1,
                        "category": "pose_subject",
                        "activity": pred.label,
                        "activity_confidence": pred.confidence,
                        "landmarks_count": len(pose.landmarks),
                    }
                )

                track_entry = {
                    "track_id": pose.person_index + 1,
                    "bbox": pose.bbox,
                    "confidence": pose.confidence,
                    "velocity": [0.0, movement["vertical_hip_velocity"]],
                    "speed": movement["center_speed"],
                    "dwell_seconds": 0.0,
                    "activity": pred.label,
                    "activity_confidence": pred.confidence,
                    "is_fall_candidate": pred.is_fall_candidate,
                    "requires_verification": pred.requires_verification,
                    "hand_raised": posture["hand_raised"],
                    "posture_metrics": posture,
                    "landmarks": pose.landmarks,
                    "activity_reasons": pred.reasons,
                    "model_source": pred.model_source,
                }
                tracks.append(track_entry)
                overlay_meta.append(
                    {
                        "activity": pred.label,
                        "is_fall_candidate": pred.is_fall_candidate,
                    }
                )

            annotated = (
                draw_pose_overlays(frame_bgr, batch.poses, overlay_meta)
                if ctx.include_frame_jpeg and batch.poses
                else frame_bgr
            )
            inference_error = batch.error

        except Exception as exc:
            logger.warning("SharedVisionEngine frame failure (stream preserved): %s", exc)
            annotated = frame_bgr
            inference_error = f"Vision processing error: {exc}"

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        with self._lock:
            self._last_inference_ms = elapsed_ms
            self._ema_inference_ms = (
                elapsed_ms if self._ema_inference_ms == 0.0 else (0.8 * self._ema_inference_ms + 0.2 * elapsed_ms)
            )
            self._frames_analyzed += 1
            self._last_error = inference_error
            model_info = self.get_status()

        model_info["is_test_mode"] = ctx.is_test_mode

        return VisionResult(
            annotated_frame=annotated,
            person_count=len(tracks),
            detections=detections,
            tracks=tracks,
            activities=activity_counts,
            profile_insights={
                "profile_slug": ctx.profile_slug,
                "fall_candidates": sum(1 for t in tracks if t.get("is_fall_candidate")),
                "hands_raised": sum(1 for t in tracks if t.get("hand_raised")),
            },
            model_info=model_info,
        )


shared_vision_engine = SharedVisionEngine()
