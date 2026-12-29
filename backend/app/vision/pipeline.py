"""Thread-safe frame processing pipeline and telemetry assembly."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from typing import Any, Callable, Dict, List, Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)


def encode_frame_jpeg(frame: np.ndarray, quality: int = 75, max_width: int = 960) -> str:
    """Resize oversized frames cleanly and encode to base64 JPEG string."""
    import base64

    if frame is None or frame.size == 0:
        raise ValueError("Cannot encode an empty video frame.")

    h, w = frame.shape[:2]
    resized = frame
    if w > max_width:
        scale = max_width / float(w)
        new_size = (max_width, max(1, int(round(h * scale))))
        resized = cv2.resize(frame, new_size, interpolation=cv2.INTER_AREA)

    ok, buffer = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        raise RuntimeError("OpenCV failed to encode frame to JPEG.")
    return base64.b64encode(buffer.tobytes()).decode("ascii")


def decode_image_bytes(raw_bytes: bytes) -> Optional[np.ndarray]:
    """Decode raw JPEG/PNG image bytes into a BGR OpenCV ndarray."""
    if not raw_bytes:
        return None
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if frame is None or frame.size == 0:
        return None
    return frame


def decode_base64_frame(data: str) -> Optional[np.ndarray]:
    """Decode a base64 string or data URL into a BGR OpenCV ndarray."""
    import base64

    if not data or not isinstance(data, str):
        return None
    payload = data.split(",", 1)[1] if "," in data and data.startswith("data:") else data
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception:
        try:
            raw = base64.b64decode(payload)
        except Exception:
            return None
    return decode_image_bytes(raw)


@dataclass
class FrameContext:
    """Metadata passed through the frame processing pipeline."""

    session_id: Optional[int]
    profile_slug: str
    camera_source: str
    is_test_mode: bool
    frames_processed: int
    fps: float
    include_frame_jpeg: bool = False
    device_index: int = 0
    timestamp_s: Optional[float] = None
    camera_id: Optional[str] = None


@dataclass
class VisionResult:
    """Structured output populated by CV hooks (Commit 3+) or empty baseline."""

    annotated_frame: Optional[np.ndarray] = None
    person_count: int = 0
    detections: List[Dict[str, Any]] = field(default_factory=list)
    tracks: List[Dict[str, Any]] = field(default_factory=list)
    ocr_items: List[Dict[str, Any]] = field(default_factory=list)
    ocr_text: str = ""
    activities: Dict[str, int] = field(default_factory=dict)
    profile_insights: Dict[str, Any] = field(default_factory=dict)
    model_info: Dict[str, Any] = field(default_factory=dict)


VisionHook = Callable[[np.ndarray, FrameContext], VisionResult]


class FramePipeline:
    """Processes video frames in memory without persisting continuous video."""

    def __init__(self) -> None:
        self._vision_hook: Optional[VisionHook] = None

    def set_vision_hook(self, hook: Optional[VisionHook]) -> None:
        """Register or clear a computer vision processor hook."""
        self._vision_hook = hook

    def process_frame(self, frame_bgr: np.ndarray, ctx: FrameContext) -> Dict[str, Any]:
        """Run frame through optional CV hook and assemble live WebSocket telemetry."""
        if frame_bgr is None or frame_bgr.size == 0:
            raise ValueError("Empty frame cannot be processed.")

        height, width = frame_bgr.shape[:2]
        vision_out = VisionResult()

        if self._vision_hook is not None:
            vision_out = self._vision_hook(frame_bgr, ctx)

        output_frame = vision_out.annotated_frame if vision_out.annotated_frame is not None else frame_bgr

        if ctx.is_test_mode:
            output_frame = output_frame.copy()
            cv2.rectangle(output_frame, (10, 10), (390, 42), (24, 38, 72), -1)
            cv2.putText(
                output_frame,
                "SYNTHETIC TEST MODE - NOT LIVE WEBCAM",
                (18, 31),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.50,
                (100, 210, 255),
                1,
                cv2.LINE_AA,
            )

        payload: Dict[str, Any] = {
            "type": "frame",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "session_id": ctx.session_id,
            "profile_slug": ctx.profile_slug,
            "is_test_mode": ctx.is_test_mode,
            "camera_source": ctx.camera_source,
            "fps": round(ctx.fps, 2),
            "frames_processed": ctx.frames_processed,
            "frame_width": int(width),
            "frame_height": int(height),
            "person_count": vision_out.person_count,
            "detections": vision_out.detections,
            "tracks": vision_out.tracks,
            "ocr_items": vision_out.ocr_items,
            "ocr_text": vision_out.ocr_text,
            "activities": vision_out.activities,
            "profile_insights": vision_out.profile_insights,
            "model_info": vision_out.model_info,
        }

        if ctx.include_frame_jpeg:
            payload["frame_jpeg"] = encode_frame_jpeg(output_frame)

        return payload
