"""MediaPipe Tasks PoseLandmarker integration with graceful missing-asset handling."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from app.core.config import get_settings

logger = logging.getLogger(__name__)

POSE_MODEL_DOWNLOAD_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task"
)

try:
    import mediapipe as mp
    from mediapipe.tasks import python as mp_tasks
    from mediapipe.tasks.python import vision as mp_vision

    MEDIAPIPE_AVAILABLE = True
    POSE_LANDMARK_NAMES = [lm.name.lower() for lm in mp_vision.PoseLandmark]
    POSE_CONNECTIONS: List[Tuple[int, int]] = [
        (int(c.start), int(c.end)) for c in mp_vision.PoseLandmarksConnections.POSE_LANDMARKS
    ]
except Exception as exc:  # pragma: no cover - import guard for degraded envs
    MEDIAPIPE_AVAILABLE = False
    mp = None  # type: ignore[assignment]
    mp_tasks = None  # type: ignore[assignment]
    mp_vision = None  # type: ignore[assignment]
    POSE_LANDMARK_NAMES = [f"landmark_{i}" for i in range(33)]
    POSE_CONNECTIONS = [
        (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
        (11, 23), (12, 24), (23, 24), (23, 25), (25, 27),
        (24, 26), (26, 28),
    ]
    logger.warning("MediaPipe Tasks import unavailable: %s", exc)


@dataclass
class PoseEstimationItem:
    """Single detected human pose with normalized landmarks and derived bounding box."""

    person_index: int
    bbox: List[int]
    confidence: float
    landmarks: List[Dict[str, float]] = field(default_factory=list)


@dataclass
class PoseEstimateBatch:
    """Batch result returned by PoseEstimator.estimate."""

    poses: List[PoseEstimationItem] = field(default_factory=list)
    model_loaded: bool = False
    status: str = "uninitialized"
    error: Optional[str] = None


def download_pose_landmarker_model(target_path: Optional[Path] = None) -> Path:
    """Explicitly download and validate the official Apache-2.0 MediaPipe PoseLandmarker Lite bundle."""
    import httpx

    settings = get_settings()
    dest = target_path or settings.resolve_path(settings.pose_model_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_suffix(".task.tmp")
    try:
        with httpx.Client(timeout=90.0, follow_redirects=True) as client:
            response = client.get(POSE_MODEL_DOWNLOAD_URL)
            response.raise_for_status()
            content = response.content
        if len(content) < 100_000:
            raise RuntimeError(
                f"Downloaded PoseLandmarker asset failed size validation ({len(content)} bytes)."
            )
        tmp_dest.write_bytes(content)
        tmp_dest.replace(dest)
    except Exception:
        if tmp_dest.exists():
            tmp_dest.unlink(missing_ok=True)
        raise
    logger.info("Downloaded MediaPipe PoseLandmarker model to %s (%d bytes)", dest, dest.stat().st_size)
    return dest


class PoseEstimator:
    """Thread-safe wrapper around MediaPipe Tasks PoseLandmarker."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        min_detection_confidence: Optional[float] = None,
        min_presence_confidence: float = 0.40,
        min_tracking_confidence: float = 0.40,
        num_poses: int = 4,
    ) -> None:
        settings = get_settings()
        self._lock = threading.RLock()
        self.model_path = settings.resolve_path(model_path or settings.pose_model_path)
        self.min_detection_confidence = float(
            min_detection_confidence
            if min_detection_confidence is not None
            else settings.detection_confidence_threshold
        )
        self.min_presence_confidence = float(min_presence_confidence)
        self.min_tracking_confidence = float(min_tracking_confidence)
        self.num_poses = int(num_poses)

        self._landmarker: Any = None
        self.model_loaded: bool = False
        self.status: str = "uninitialized"
        self.last_error: Optional[str] = None

        self._initialize_landmarker()

    def _close_locked(self) -> None:
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:
                pass
            self._landmarker = None
        self.model_loaded = False

    def _initialize_landmarker(self) -> None:
        with self._lock:
            self._close_locked()
            if not MEDIAPIPE_AVAILABLE:
                self.status = "mediapipe_unavailable"
                self.last_error = "MediaPipe Tasks runtime is unavailable in Python environment."
                return

            if not self.model_path.exists():
                self.status = "model_asset_missing"
                self.last_error = (
                    f"PoseLandmarker model asset not found at '{self.model_path}'. "
                    "Download pose_landmarker_lite.task or configure POSE_MODEL_PATH."
                )
                logger.info(self.last_error)
                return

            try:
                base_options = mp_tasks.BaseOptions(model_asset_path=str(self.model_path))
                options = mp_vision.PoseLandmarkerOptions(
                    base_options=base_options,
                    running_mode=mp_vision.RunningMode.IMAGE,
                    num_poses=self.num_poses,
                    min_pose_detection_confidence=self.min_detection_confidence,
                    min_pose_presence_confidence=self.min_presence_confidence,
                    min_tracking_confidence=self.min_tracking_confidence,
                )
                self._landmarker = mp_vision.PoseLandmarker.create_from_options(options)
                self.model_loaded = True
                self.status = "ready"
                self.last_error = None
                logger.info("MediaPipe PoseLandmarker initialized from %s", self.model_path)
            except Exception as exc:
                self._close_locked()
                self.status = "model_load_error"
                self.last_error = f"Failed to initialize PoseLandmarker: {exc}"
                logger.warning(self.last_error)

    def reconfigure(
        self,
        min_detection_confidence: Optional[float] = None,
        min_presence_confidence: Optional[float] = None,
        min_tracking_confidence: Optional[float] = None,
        num_poses: Optional[int] = None,
        model_path: Optional[str] = None,
    ) -> None:
        """Update confidence thresholds or model path cleanly at runtime."""
        with self._lock:
            if min_detection_confidence is not None:
                self.min_detection_confidence = max(0.05, min(0.95, float(min_detection_confidence)))
            if min_presence_confidence is not None:
                self.min_presence_confidence = max(0.05, min(0.95, float(min_presence_confidence)))
            if min_tracking_confidence is not None:
                self.min_tracking_confidence = max(0.05, min(0.95, float(min_tracking_confidence)))
            if num_poses is not None:
                self.num_poses = max(1, min(10, int(num_poses)))
            if model_path is not None:
                self.model_path = get_settings().resolve_path(model_path)
            self._initialize_landmarker()

    def reload(self) -> None:
        """Attempt to load or reload the configured model asset."""
        self._initialize_landmarker()

    def close(self) -> None:
        """Release underlying MediaPipe native resources."""
        with self._lock:
            self._close_locked()
            self.status = "closed"

    def estimate(self, frame_bgr: np.ndarray) -> PoseEstimateBatch:
        """Run MediaPipe PoseLandmarker on a BGR frame safely in memory."""
        with self._lock:
            landmarker = self._landmarker
            if landmarker is None or not self.model_loaded:
                return PoseEstimateBatch(
                    poses=[],
                    model_loaded=False,
                    status=self.status,
                    error=self.last_error,
                )

            try:
                h, w = frame_bgr.shape[:2]
                rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                raw_result = landmarker.detect(mp_image)
                poses = self._extract_poses(raw_result, w, h)
                self.last_error = None
                self.status = "ready"
                return PoseEstimateBatch(
                    poses=poses,
                    model_loaded=True,
                    status="ready",
                    error=None,
                )
            except Exception as exc:
                self.last_error = f"Pose inference error: {exc}"
                logger.warning(self.last_error)
                return PoseEstimateBatch(
                    poses=[],
                    model_loaded=self.model_loaded,
                    status="inference_error",
                    error=self.last_error,
                )

    def _extract_poses(
        self,
        raw_result: Any,
        frame_width: int,
        frame_height: int,
    ) -> List[PoseEstimationItem]:
        pose_lists = getattr(raw_result, "pose_landmarks", None) or []
        extracted: List[PoseEstimationItem] = []

        for person_idx, raw_landmarks in enumerate(pose_lists):
            landmarks: List[Dict[str, float]] = []
            xs: List[float] = []
            ys: List[float] = []
            scores: List[float] = []

            for lm_idx, lm in enumerate(raw_landmarks):
                x = float(getattr(lm, "x", 0.0))
                y = float(getattr(lm, "y", 0.0))
                z = float(getattr(lm, "z", 0.0))
                vis = float(getattr(lm, "visibility", 1.0) or 0.0)
                pres = float(getattr(lm, "presence", 1.0) or 0.0)
                score = max(vis, pres)

                landmarks.append(
                    {
                        "index": float(lm_idx),
                        "x": round(x, 5),
                        "y": round(y, 5),
                        "z": round(z, 5),
                        "visibility": round(vis, 4),
                        "presence": round(pres, 4),
                    }
                )
                if score >= 0.25 and -0.1 <= x <= 1.1 and -0.1 <= y <= 1.1:
                    xs.append(max(0.0, min(1.0, x)) * frame_width)
                    ys.append(max(0.0, min(1.0, y)) * frame_height)
                scores.append(score)

            if not scores:
                continue

            confidence = round(sum(scores) / len(scores), 4)
            if confidence < self.min_detection_confidence:
                continue

            if xs and ys:
                pad_x = max(12.0, 0.04 * frame_width)
                pad_y = max(16.0, 0.05 * frame_height)
                x1 = max(0, int(round(min(xs) - pad_x)))
                y1 = max(0, int(round(min(ys) - pad_y)))
                x2 = min(frame_width - 1, int(round(max(xs) + pad_x)))
                y2 = min(frame_height - 1, int(round(max(ys) + pad_y)))
            else:
                x1, y1, x2, y2 = 0, 0, frame_width - 1, frame_height - 1

            extracted.append(
                PoseEstimationItem(
                    person_index=person_idx,
                    bbox=[x1, y1, x2, y2],
                    confidence=confidence,
                    landmarks=landmarks,
                )
            )

        return extracted


def draw_pose_overlays(
    frame_bgr: np.ndarray,
    poses: List[PoseEstimationItem],
    activities: Optional[List[Dict[str, Any]]] = None,
) -> np.ndarray:
    """Render pose skeleton connections, bounding boxes, and activity labels onto a frame copy."""
    if not poses:
        return frame_bgr

    canvas = frame_bgr.copy()
    h, w = canvas.shape[:2]

    for idx, pose in enumerate(poses):
        x1, y1, x2, y2 = pose.bbox
        activity_info = activities[idx] if activities and idx < len(activities) else {}
        label = str(activity_info.get("activity", "person"))
        is_fall = bool(activity_info.get("is_fall_candidate", False))
        color = (72, 92, 244) if is_fall else (246, 165, 59)  # Rose-red for fall candidate, Azure for normal

        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        tag = f"#{idx + 1} {label} ({pose.confidence:.2f})"
        cv2.rectangle(canvas, (x1, max(0, y1 - 24)), (min(w - 1, x1 + len(tag) * 8 + 12), y1), color, -1)
        cv2.putText(
            canvas,
            tag,
            (x1 + 6, max(16, y1 - 7)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (15, 23, 42),
            1,
            cv2.LINE_AA,
        )

        # Draw skeleton connections
        lms = pose.landmarks
        for start_idx, end_idx in POSE_CONNECTIONS:
            if start_idx < len(lms) and end_idx < len(lms):
                p1 = lms[start_idx]
                p2 = lms[end_idx]
                if max(p1["visibility"], p1["presence"]) >= 0.25 and max(p2["visibility"], p2["presence"]) >= 0.25:
                    pt1 = (int(round(p1["x"] * w)), int(round(p1["y"] * h)))
                    pt2 = (int(round(p2["x"] * w)), int(round(p2["y"] * h)))
                    cv2.line(canvas, pt1, pt2, (235, 200, 90), 2, cv2.LINE_AA)

        # Draw landmark keypoints
        for lm in lms:
            if max(lm["visibility"], lm["presence"]) >= 0.25:
                px = int(round(lm["x"] * w))
                py = int(round(lm["y"] * h))
                cv2.circle(canvas, (px, py), 3, (255, 240, 180), -1, cv2.LINE_AA)

    return canvas


if __name__ == "__main__":  # pragma: no cover
    import argparse

    parser = argparse.ArgumentParser(description="MediaPipe PoseLandmarker model helper")
    parser.add_argument("--download", action="store_true", help="Download pose_landmarker_lite.task")
    args = parser.parse_args()
    if args.download:
        path = download_pose_landmarker_model()
        print(f"Downloaded PoseLandmarker bundle to: {path}")
