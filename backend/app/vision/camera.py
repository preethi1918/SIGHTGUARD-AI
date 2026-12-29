"""Webcam device discovery, OpenCV capture lifecycle, and browser/test frame ingestion."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import math
import platform
import threading
import time
from typing import Any, Callable, Dict, List, Literal, Optional

import cv2
import numpy as np
from sqlalchemy import select

from app.core.config import get_settings
import app.database.session as db_session
from app.database.models import IntelligenceProfile, MonitoringSession
from app.vision.pipeline import FrameContext, FramePipeline

logger = logging.getLogger(__name__)

CameraSource = Literal["browser_webcam", "opencv_webcam", "synthetic_test"]


@dataclass
class CameraDeviceInfo:
    """Represents a discoverable camera input option."""

    index: int
    name: str
    available: bool
    source_type: CameraSource


def _open_capture(device_index: int) -> cv2.VideoCapture:
    """Open VideoCapture using fast DirectShow backend on Windows when available."""
    if platform.system() == "Windows":
        cap = cv2.VideoCapture(device_index, cv2.CAP_DSHOW)
        if cap.isOpened():
            return cap
        cap.release()
    return cv2.VideoCapture(device_index)


def enumerate_opencv_devices(max_indices: int = 3) -> List[CameraDeviceInfo]:
    """Probe local OpenCV camera indices gracefully without requiring hardware."""
    devices: List[CameraDeviceInfo] = []
    for idx in range(max_indices):
        cap = None
        try:
            cap = _open_capture(idx)
            if cap is not None and cap.isOpened():
                devices.append(
                    CameraDeviceInfo(
                        index=idx,
                        name=f"Local Camera {idx}",
                        available=True,
                        source_type="opencv_webcam",
                    )
                )
        except Exception as exc:
            logger.debug("Camera probe index %s failed: %s", idx, exc)
        finally:
            if cap is not None:
                cap.release()
    return devices


def generate_synthetic_test_frame(frame_idx: int, width: int = 640, height: int = 480) -> np.ndarray:
    """Generate a clearly labeled diagnostic test frame when hardware is absent."""
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:] = (28, 18, 10)  # Deep navy-slate BGR background

    # Subtle diagnostic grid
    for x in range(0, width, 40):
        cv2.line(frame, (x, 0), (x, height), (45, 32, 20), 1)
    for y in range(0, height, 40):
        cv2.line(frame, (0, y), (width, y), (45, 32, 20), 1)

    # Moving synthetic subject marker for stream verification
    cx = int(width * 0.5 + math.sin(frame_idx * 0.08) * (width * 0.25))
    cy = int(height * 0.55)
    cv2.circle(frame, (cx, cy - 55), 26, (235, 165, 65), 2)
    cv2.rectangle(frame, (cx - 32, cy - 25), (cx + 32, cy + 75), (235, 165, 65), 2)
    cv2.putText(
        frame,
        f"Test Frame #{frame_idx}",
        (14, height - 18),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (180, 210, 240),
        1,
        cv2.LINE_AA,
    )
    return frame


class CameraStreamManager:
    """Coordinates camera lifecycle, DB monitoring sessions, and frame streaming."""

    def __init__(self, pipeline: Optional[FramePipeline] = None) -> None:
        self.pipeline = pipeline or FramePipeline()
        self._lock = threading.RLock()
        self._running = False
        self._source: str = "idle"
        self._device_index: int = 0
        self._device_label: str = "No Active Camera"
        self._session_id: Optional[int] = None
        self._frames_processed: int = 0
        self._fps: float = 0.0
        self._last_frame_ts: Optional[float] = None
        self._last_error: Optional[str] = None
        self._capture: Optional[cv2.VideoCapture] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._broadcaster: Optional[Callable[[Dict[str, Any]], None]] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_broadcaster(
        self,
        loop: Optional[asyncio.AbstractEventLoop],
        callback: Optional[Callable[[Dict[str, Any]], None]],
    ) -> None:
        """Attach an async-aware callback for background frame emission."""
        with self._lock:
            self._loop = loop
            self._broadcaster = callback

    def _get_active_profile_slug(self) -> str:
        try:
            with db_session.SessionLocal() as db:
                profile = db.scalar(
                    select(IntelligenceProfile).where(IntelligenceProfile.is_active.is_(True))
                )
                if profile:
                    return profile.slug
        except Exception as exc:
            logger.debug("Could not query active profile slug: %s", exc)
        return "workplace_safety"

    def _create_session(self, source: str, device_index: int, device_label: str) -> int:
        profile_slug = self._get_active_profile_slug()
        with db_session.SessionLocal() as db:
            # Close any dangling active sessions cleanly
            dangling = db.scalars(
                select(MonitoringSession).where(MonitoringSession.status == "active")
            ).all()
            now = datetime.now(timezone.utc)
            for item in dangling:
                item.status = "stopped"
                item.ended_at = now

            session = MonitoringSession(
                profile_slug=profile_slug,
                camera_source=source,
                device_index=device_index,
                device_label=device_label,
                status="active",
                frames_processed=0,
                avg_fps=0.0,
            )
            db.add(session)
            db.commit()
            db.refresh(session)
            return session.id

    def _close_session(self, session_id: Optional[int], frames: int, fps: float, status: str = "stopped") -> None:
        if session_id is None:
            return
        try:
            with db_session.SessionLocal() as db:
                session = db.get(MonitoringSession, session_id)
                if session is not None:
                    session.status = status
                    session.frames_processed = frames
                    session.avg_fps = round(fps, 2)
                    session.ended_at = datetime.now(timezone.utc)
                    db.commit()
        except Exception as exc:
            logger.warning("Failed to close MonitoringSession %s: %s", session_id, exc)

    def get_status(self) -> Dict[str, Any]:
        """Return current stream and monitoring session state."""
        with self._lock:
            return {
                "running": self._running,
                "source": self._source,
                "device_index": self._device_index,
                "device_label": self._device_label,
                "session_id": self._session_id,
                "frames_processed": self._frames_processed,
                "fps": round(self._fps, 2),
                "is_test_mode": self._source == "synthetic_test",
                "last_error": self._last_error,
                "active_profile_slug": self._get_active_profile_slug(),
            }

    def start(
        self,
        source: CameraSource = "browser_webcam",
        device_index: int = 0,
        device_label: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Start monitoring session for browser webcam, OpenCV webcam, or synthetic test mode."""
        settings = get_settings()
        if settings.privacy_continuous_recording:
            logger.warning("Continuous recording flag overridden: privacy-first policy enforces no disk recording.")

        self.stop()

        with self._lock:
            self._last_error = None
            resolved_label = device_label or (
                "Diagnostic Test Stream (Not Live Webcam)"
                if source == "synthetic_test"
                else f"Camera Device {device_index}"
            )

            if source == "opencv_webcam":
                cap = _open_capture(device_index)
                if cap is None or not cap.isOpened():
                    if cap is not None:
                        cap.release()
                    self._last_error = f"OpenCV camera device {device_index} is unavailable."
                    raise RuntimeError(self._last_error)
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.camera_width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.camera_height)
                cap.set(cv2.CAP_PROP_FPS, settings.camera_fps)
                self._capture = cap

            self._running = True
            self._source = source
            self._device_index = device_index
            self._device_label = resolved_label
            self._frames_processed = 0
            self._fps = 0.0
            self._last_frame_ts = None
            self._stop_event.clear()
            self._session_id = self._create_session(source, device_index, resolved_label)

            if source in ("opencv_webcam", "synthetic_test"):
                self._worker_thread = threading.Thread(
                    target=self._capture_loop,
                    name=f"sightguard-{source}",
                    daemon=True,
                )
                self._worker_thread.start()

            return self.get_status()

    def stop(self) -> Dict[str, Any]:
        """Stop active camera stream, release capture handle, and finalize DB session."""
        thread_to_join: Optional[threading.Thread] = None
        with self._lock:
            if not self._running and self._capture is None and self._session_id is None:
                return self.get_status()

            self._stop_event.set()
            thread_to_join = self._worker_thread
            self._worker_thread = None

        if thread_to_join is not None and thread_to_join.is_alive():
            thread_to_join.join(timeout=2.0)

        with self._lock:
            if self._capture is not None:
                try:
                    self._capture.release()
                except Exception:
                    pass
                self._capture = None

            closed_session_id = self._session_id
            frames = self._frames_processed
            fps = self._fps
            self._running = False
            self._source = "idle"
            self._session_id = None
            self._last_frame_ts = None

        self._close_session(closed_session_id, frames, fps, status="stopped")
        return self.get_status()

    def shutdown(self) -> None:
        """Graceful shutdown hook during FastAPI lifespan teardown."""
        self.stop()

    def _update_fps_locked(self) -> None:
        now = time.perf_counter()
        if self._last_frame_ts is not None:
            dt = max(1e-4, now - self._last_frame_ts)
            inst_fps = min(120.0, 1.0 / dt)
            self._fps = inst_fps if self._fps == 0.0 else (0.8 * self._fps + 0.2 * inst_fps)
        self._last_frame_ts = now
        self._frames_processed += 1

    def ingest_frame(
        self,
        frame_bgr: np.ndarray,
        include_frame_jpeg: bool = False,
        source_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Process a single incoming frame (from browser webcam or API test) in memory."""
        with self._lock:
            if not self._running:
                # Auto-arm a browser_webcam session if a WebSocket frame arrives first
                self._running = True
                self._source = source_override or "browser_webcam"
                self._device_label = "Browser Webcam"
                self._frames_processed = 0
                self._fps = 0.0
                self._last_frame_ts = None
                self._session_id = self._create_session(
                    self._source, self._device_index, self._device_label
                )

            self._update_fps_locked()
            ctx = FrameContext(
                session_id=self._session_id,
                profile_slug=self._get_active_profile_slug(),
                camera_source=source_override or self._source,
                is_test_mode=(self._source == "synthetic_test"),
                frames_processed=self._frames_processed,
                fps=self._fps,
                include_frame_jpeg=include_frame_jpeg,
                device_index=self._device_index,
            )

        return self.pipeline.process_frame(frame_bgr, ctx)

    def _capture_loop(self) -> None:
        """Background frame generator for OpenCV webcam or explicit synthetic test mode."""
        settings = get_settings()
        target_interval = 1.0 / max(1, settings.camera_fps)
        frame_idx = 0

        while not self._stop_event.is_set():
            loop_start = time.perf_counter()
            frame: Optional[np.ndarray] = None

            with self._lock:
                source = self._source
                cap = self._capture

            if source == "opencv_webcam":
                if cap is None or not cap.isOpened():
                    with self._lock:
                        self._last_error = "OpenCV camera stream disconnected."
                    break
                ok, grabbed = cap.read()
                if not ok or grabbed is None:
                    with self._lock:
                        self._last_error = "Failed to read frame from OpenCV webcam."
                    time.sleep(0.1)
                    continue
                frame = grabbed
            elif source == "synthetic_test":
                frame = generate_synthetic_test_frame(
                    frame_idx, width=settings.camera_width, height=settings.camera_height
                )
            else:
                break

            frame_idx += 1
            try:
                telemetry = self.ingest_frame(frame, include_frame_jpeg=True)
                self._emit_telemetry(telemetry)
            except Exception as exc:
                logger.warning("Capture loop frame processing error: %s", exc)

            elapsed = time.perf_counter() - loop_start
            sleep_for = target_interval - elapsed
            if sleep_for > 0:
                self._stop_event.wait(sleep_for)

    def _emit_telemetry(self, telemetry: Dict[str, Any]) -> None:
        with self._lock:
            loop = self._loop
            broadcaster = self._broadcaster
        if loop is not None and broadcaster is not None and not loop.is_closed():
            try:
                asyncio.run_coroutine_threadsafe(broadcaster(telemetry), loop)
            except Exception as exc:
                logger.debug("Telemetry broadcast skipped: %s", exc)


camera_manager = CameraStreamManager()
