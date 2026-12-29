"""Isolated multi-camera management, per-camera tracking, health, and streaming sessions."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional

import cv2
import numpy as np
from sqlalchemy import func, select

from app.core.config import get_settings
import app.database.session as db_session
from app.database.models import (
    DetectionEvent,
    IntelligenceProfile,
    MonitoringSession,
    RegisteredCamera,
    SafetyIncident,
)
from app.detection.tracker import MultiPersonTracker
from app.vision.camera import _open_capture, generate_synthetic_test_frame
from app.vision.pipeline import FrameContext, FramePipeline
from app.vision.shared_engine import shared_vision_engine

logger = logging.getLogger(__name__)


@dataclass
class CameraSlot:
    """Isolated runtime state for a single registered camera."""

    camera_id: str
    lock: threading.RLock = field(default_factory=threading.RLock)
    tracker: MultiPersonTracker = field(default_factory=MultiPersonTracker)
    pipeline: FramePipeline = field(default_factory=FramePipeline)
    running: bool = False
    source: str = "idle"
    device_index: int = 0
    device_label: str = "Camera"
    session_id: Optional[int] = None
    frames_processed: int = 0
    fps: float = 0.0
    started_at_mono: Optional[float] = None
    last_frame_ts: Optional[float] = None
    last_error: Optional[str] = None
    capture: Optional[cv2.VideoCapture] = None
    worker_thread: Optional[threading.Thread] = None
    stop_event: threading.Event = field(default_factory=threading.Event)
    loop: Optional[asyncio.AbstractEventLoop] = None
    broadcaster: Optional[Callable[[Dict[str, Any]], None]] = None

    def __post_init__(self) -> None:
        self.pipeline.set_vision_hook(
            lambda frame, ctx: shared_vision_engine.process_with_tracker(
                frame, ctx, tracker=self.tracker
            )
        )


class MultiCameraManager:
    """Coordinates independent camera streams with fault isolation per camera."""

    def __init__(self) -> None:
        self._registry_lock = threading.RLock()
        self._slots: Dict[str, CameraSlot] = {}
        self._cached_profile_slug: str = "workplace_safety"
        self._cached_profile_at: float = 0.0

    def _get_or_create_slot(self, camera_id: str) -> CameraSlot:
        with self._registry_lock:
            slot = self._slots.get(camera_id)
            if slot is None:
                slot = CameraSlot(camera_id=camera_id)
                self._slots[camera_id] = slot
            return slot

    def set_broadcaster(
        self,
        camera_id: str,
        loop: Optional[asyncio.AbstractEventLoop],
        callback: Optional[Callable[[Dict[str, Any]], None]],
    ) -> None:
        slot = self._get_or_create_slot(camera_id)
        with slot.lock:
            slot.loop = loop
            slot.broadcaster = callback

    def _active_profile_slug(self) -> str:
        now = time.monotonic()
        if (now - self._cached_profile_at) < 1.0:
            return self._cached_profile_slug
        try:
            with db_session.SessionLocal() as db:
                prof = db.scalar(
                    select(IntelligenceProfile).where(IntelligenceProfile.is_active.is_(True))
                )
                if prof:
                    self._cached_profile_slug = prof.slug
                    self._cached_profile_at = now
                    return prof.slug
        except Exception:
            pass
        return self._cached_profile_slug

    def _update_camera_db_status(
        self,
        camera_id: str,
        status: str,
        last_error: Optional[str] = None,
    ) -> None:
        try:
            with db_session.SessionLocal() as db:
                cam = db.scalar(
                    select(RegisteredCamera).where(RegisteredCamera.camera_id == camera_id)
                )
                if cam is not None:
                    cam.status = status
                    cam.last_error = last_error
                    cam.last_heartbeat_at = datetime.now(timezone.utc)
                    db.commit()
        except Exception as exc:
            logger.debug("Camera DB status update skipped for %s: %s", camera_id, exc)

    def _create_session(self, cam: RegisteredCamera, source: str, device_index: int) -> int:
        profile_slug = self._active_profile_slug()
        with db_session.SessionLocal() as db:
            active_old = db.scalars(
                select(MonitoringSession).where(
                    MonitoringSession.camera_id == cam.camera_id,
                    MonitoringSession.status == "active",
                )
            ).all()
            now = datetime.now(timezone.utc)
            for row in active_old:
                row.status = "stopped"
                row.ended_at = now

            sess = MonitoringSession(
                profile_slug=profile_slug,
                camera_source=source,
                camera_id=cam.camera_id,
                device_index=device_index,
                device_label=cam.name,
                status="active",
                frames_processed=0,
                avg_fps=0.0,
            )
            db.add(sess)
            db.commit()
            db.refresh(sess)
            return sess.id

    def _close_session(self, session_id: Optional[int], frames: int, fps: float, status: str) -> None:
        if session_id is None:
            return
        try:
            with db_session.SessionLocal() as db:
                sess = db.get(MonitoringSession, session_id)
                if sess is not None:
                    sess.status = status
                    sess.frames_processed = frames
                    sess.avg_fps = round(fps, 2)
                    sess.ended_at = datetime.now(timezone.utc)
                    db.commit()
        except Exception as exc:
            logger.warning("Failed to close camera session %s: %s", session_id, exc)

    def start_camera(
        self,
        camera_id: str,
        source_override: Optional[str] = None,
        device_index_override: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Start an isolated monitoring stream for a registered camera."""
        with db_session.SessionLocal() as db:
            cam = db.scalar(
                select(RegisteredCamera).where(RegisteredCamera.camera_id == camera_id)
            )
            if cam is None:
                raise KeyError(f"Camera '{camera_id}' is not registered.")
            if not cam.enabled:
                raise PermissionError(f"Camera '{camera_id}' is disabled.")
            source = source_override or cam.source_type
            dev_idx = device_index_override if device_index_override is not None else cam.device_index
            cam_name = cam.name

        self.stop_camera(camera_id)
        slot = self._get_or_create_slot(camera_id)
        settings = get_settings()

        with slot.lock:
            slot.last_error = None
            if source == "opencv_webcam":
                try:
                    cap = _open_capture(dev_idx)
                    if cap is None or not cap.isOpened():
                        if cap is not None:
                            cap.release()
                        raise RuntimeError(f"OpenCV camera device {dev_idx} unavailable for '{camera_id}'.")
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.camera_width)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.camera_height)
                    cap.set(cv2.CAP_PROP_FPS, settings.camera_fps)
                    slot.capture = cap
                except Exception as exc:
                    slot.last_error = str(exc)
                    slot.running = False
                    slot.source = "error"
                    self._update_camera_db_status(camera_id, "degraded", str(exc))
                    raise RuntimeError(str(exc)) from exc

            with db_session.SessionLocal() as db:
                cam = db.scalar(
                    select(RegisteredCamera).where(RegisteredCamera.camera_id == camera_id)
                )
                assert cam is not None
                session_id = self._create_session(cam, source, dev_idx)

            slot.running = True
            slot.source = source
            slot.device_index = dev_idx
            slot.device_label = cam_name
            slot.session_id = session_id
            slot.frames_processed = 0
            slot.fps = 0.0
            slot.started_at_mono = time.monotonic()
            slot.last_frame_ts = None
            slot.stop_event.clear()
            slot.tracker.reset()

            self._update_camera_db_status(camera_id, "active", None)

            if source in ("opencv_webcam", "synthetic_test"):
                slot.worker_thread = threading.Thread(
                    target=self._capture_loop,
                    args=(slot,),
                    name=f"sightguard-cam-{camera_id}",
                    daemon=True,
                )
                slot.worker_thread.start()

            return self.get_slot_status(camera_id)

    def stop_camera(self, camera_id: str, final_status: str = "idle") -> Dict[str, Any]:
        """Stop an individual camera stream without affecting other cameras."""
        slot = self._get_or_create_slot(camera_id)
        thread_to_join: Optional[threading.Thread] = None

        with slot.lock:
            if not slot.running and slot.capture is None and slot.session_id is None:
                return self.get_slot_status(camera_id)
            slot.stop_event.set()
            thread_to_join = slot.worker_thread
            slot.worker_thread = None

        if thread_to_join is not None and thread_to_join.is_alive():
            thread_to_join.join(timeout=2.0)

        with slot.lock:
            if slot.capture is not None:
                try:
                    slot.capture.release()
                except Exception:
                    pass
                slot.capture = None

            session_id = slot.session_id
            frames = slot.frames_processed
            fps = slot.fps
            slot.running = False
            slot.source = "idle"
            slot.session_id = None
            slot.started_at_mono = None
            slot.last_frame_ts = None

        self._close_session(session_id, frames, fps, status="stopped")
        self._update_camera_db_status(camera_id, final_status, slot.last_error)
        return self.get_slot_status(camera_id)

    def ingest_frame(
        self,
        camera_id: str,
        frame_bgr: np.ndarray,
        include_frame_jpeg: bool = False,
        source_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Process a frame for one camera using its isolated tracker and session."""
        slot = self._get_or_create_slot(camera_id)
        with slot.lock:
            if not slot.running:
                with db_session.SessionLocal() as db:
                    cam = db.scalar(
                        select(RegisteredCamera).where(RegisteredCamera.camera_id == camera_id)
                    )
                    if cam is None:
                        raise KeyError(f"Camera '{camera_id}' is not registered.")
                    if not cam.enabled:
                        raise PermissionError(f"Camera '{camera_id}' is disabled.")
                    src = source_override or cam.source_type
                    session_id = self._create_session(cam, src, cam.device_index)
                    slot.device_index = cam.device_index
                    slot.device_label = cam.name
                slot.running = True
                slot.source = source_override or "browser_webcam"
                slot.session_id = session_id
                slot.frames_processed = 0
                slot.fps = 0.0
                slot.started_at_mono = time.monotonic()
                slot.last_frame_ts = None
                self._update_camera_db_status(camera_id, "active", None)

            now = time.perf_counter()
            if slot.last_frame_ts is not None:
                dt = max(1e-4, now - slot.last_frame_ts)
                inst_fps = min(120.0, 1.0 / dt)
                slot.fps = inst_fps if slot.fps == 0.0 else (0.8 * slot.fps + 0.2 * inst_fps)
            slot.last_frame_ts = now
            slot.frames_processed += 1

            ctx = FrameContext(
                session_id=slot.session_id,
                profile_slug=self._active_profile_slug(),
                camera_source=source_override or slot.source,
                is_test_mode=(slot.source == "synthetic_test"),
                frames_processed=slot.frames_processed,
                fps=slot.fps,
                include_frame_jpeg=include_frame_jpeg,
                device_index=slot.device_index,
                camera_id=camera_id,
            )

        try:
            telemetry = slot.pipeline.process_frame(frame_bgr, ctx)
            telemetry["camera_id"] = camera_id
            return telemetry
        except Exception as exc:
            with slot.lock:
                slot.last_error = str(exc)
            self._update_camera_db_status(camera_id, "degraded", str(exc))
            raise

    def _capture_loop(self, slot: CameraSlot) -> None:
        settings = get_settings()
        target_interval = 1.0 / max(1, settings.camera_fps)
        frame_idx = 0

        while not slot.stop_event.is_set():
            loop_start = time.perf_counter()
            frame: Optional[np.ndarray] = None

            with slot.lock:
                source = slot.source
                cap = slot.capture

            try:
                if source == "opencv_webcam":
                    if cap is None or not cap.isOpened():
                        raise RuntimeError("OpenCV capture disconnected.")
                    ok, grabbed = cap.read()
                    if not ok or grabbed is None:
                        raise RuntimeError("Failed reading frame from OpenCV camera.")
                    frame = grabbed
                elif source == "synthetic_test":
                    frame = generate_synthetic_test_frame(
                        frame_idx, width=settings.camera_width, height=settings.camera_height
                    )
                else:
                    break

                frame_idx += 1
                telemetry = self.ingest_frame(slot.camera_id, frame, include_frame_jpeg=True)
                self._emit_slot_telemetry(slot, telemetry)
            except Exception as exc:
                logger.warning("Isolated camera %s failure: %s", slot.camera_id, exc)
                with slot.lock:
                    slot.last_error = str(exc)
                    slot.running = False
                    slot.source = "error"
                    if slot.capture is not None:
                        try:
                            slot.capture.release()
                        except Exception:
                            pass
                        slot.capture = None
                    sess_id = slot.session_id
                    frames = slot.frames_processed
                    fps = slot.fps
                    slot.session_id = None
                self._close_session(sess_id, frames, fps, status="error")
                self._update_camera_db_status(slot.camera_id, "degraded", str(exc))
                self._emit_slot_telemetry(
                    slot,
                    {
                        "type": "error",
                        "camera_id": slot.camera_id,
                        "detail": str(exc),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                )
                break

            elapsed = time.perf_counter() - loop_start
            sleep_for = target_interval - elapsed
            if sleep_for > 0:
                slot.stop_event.wait(sleep_for)

    def _emit_slot_telemetry(self, slot: CameraSlot, telemetry: Dict[str, Any]) -> None:
        with slot.lock:
            loop = slot.loop
            broadcaster = slot.broadcaster
        if loop is not None and broadcaster is not None and not loop.is_closed():
            try:
                asyncio.run_coroutine_threadsafe(broadcaster(telemetry), loop)
            except Exception:
                pass

    def get_slot_status(self, camera_id: str) -> Dict[str, Any]:
        slot = self._get_or_create_slot(camera_id)
        with slot.lock:
            uptime = (
                round(max(0.0, time.monotonic() - slot.started_at_mono), 1)
                if slot.running and slot.started_at_mono is not None
                else 0.0
            )
            return {
                "camera_id": camera_id,
                "running": slot.running,
                "source": slot.source,
                "session_id": slot.session_id,
                "frames_processed": slot.frames_processed,
                "fps": round(slot.fps, 2),
                "uptime_seconds": uptime,
                "is_test_mode": slot.source == "synthetic_test",
                "last_error": slot.last_error,
            }

    def list_cameras_with_health(self, db: Session) -> List[Dict[str, Any]]:
        cameras = db.scalars(select(RegisteredCamera).order_by(RegisteredCamera.id)).all()
        items: List[Dict[str, Any]] = []
        for cam in cameras:
            slot_info = self.get_slot_status(cam.camera_id)
            open_incidents = db.scalar(
                select(func.count(SafetyIncident.id))
                .join(DetectionEvent, SafetyIncident.event_id == DetectionEvent.id)
                .where(
                    SafetyIncident.status != "resolved",
                    DetectionEvent.dedup_key.like(f"%:{cam.camera_id}"),
                )
            )
            total_incidents = db.scalar(
                select(func.count(SafetyIncident.id))
                .join(DetectionEvent, SafetyIncident.event_id == DetectionEvent.id)
                .where(DetectionEvent.dedup_key.like(f"%:{cam.camera_id}"))
            )
            effective_status = (
                "disabled"
                if not cam.enabled
                else "active"
                if slot_info["running"]
                else cam.status
            )
            items.append(
                {
                    "id": cam.id,
                    "camera_id": cam.camera_id,
                    "name": cam.name,
                    "location": cam.location,
                    "source_type": cam.source_type,
                    "device_index": cam.device_index,
                    "browser_device_id": cam.browser_device_id,
                    "enabled": cam.enabled,
                    "status": effective_status,
                    "running": slot_info["running"],
                    "session_id": slot_info["session_id"],
                    "frames_processed": slot_info["frames_processed"],
                    "fps": slot_info["fps"],
                    "uptime_seconds": slot_info["uptime_seconds"],
                    "is_test_mode": slot_info["is_test_mode"],
                    "last_error": slot_info["last_error"] or cam.last_error,
                    "open_incidents": int(open_incidents or 0),
                    "total_incidents": int(total_incidents or 0),
                    "created_at": cam.created_at,
                    "updated_at": cam.updated_at,
                }
            )
        return items

    def shutdown(self) -> None:
        """Stop all active camera slots cleanly during server shutdown."""
        with self._registry_lock:
            cam_ids = list(self._slots.keys())
        for cid in cam_ids:
            try:
                self.stop_camera(cid)
            except Exception:
                pass


multi_camera_manager = MultiCameraManager()
