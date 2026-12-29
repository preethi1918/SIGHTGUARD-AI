"""Inference scheduling, frame sampling, backpressure, resolution scaling, and CPU/RAM telemetry."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import os
import platform
import threading
import time
from typing import Any, Deque, Dict, Optional, Tuple

import cv2
import numpy as np


def _get_process_memory_rss_mb() -> float:
    """Measure current process Resident Set Size (RSS) in MiB cross-platform."""
    if platform.system() == "Windows":
        try:
            import ctypes
            from ctypes import wintypes

            class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = _PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            handle = kernel32.GetCurrentProcess()
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return round(float(counters.WorkingSetSize) / (1024.0 * 1024.0), 2)
        except Exception:
            pass
    try:
        with open("/proc/self/statm", "r", encoding="utf-8") as fh:
            pages = int(fh.read().split()[1])
        return round((pages * os.sysconf("SC_PAGE_SIZE")) / (1024.0 * 1024.0), 2)
    except Exception:
        return 0.0


def resize_for_inference(
    frame_bgr: np.ndarray,
    max_width: int,
    max_height: int,
) -> Tuple[np.ndarray, float]:
    """Preserve aspect ratio while bounding frame size for efficient inference."""
    h, w = frame_bgr.shape[:2]
    if w <= max_width and h <= max_height:
        return frame_bgr, 1.0
    scale = min(float(max_width) / float(max(1, w)), float(max_height) / float(max(1, h)))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    resized = cv2.resize(frame_bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)
    return resized, scale


@dataclass
class ScheduleDecision:
    """Result of evaluating whether an incoming frame should run inference."""

    should_run: bool
    reason: str


class PerformanceMonitor:
    """Thread-safe frame scheduler, backpressure guard, and resource telemetry tracker."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.sample_every_n_frames: int = 1
        self.max_processing_width: int = 640
        self.max_processing_height: int = 480
        self.min_inference_interval_ms: float = 0.0
        self.max_inflight_frames: int = 4
        self.consecutive_error_recovery_threshold: int = 3

        self._inflight: int = 0
        self._frames_total: int = 0
        self._frames_analyzed: int = 0
        self._frames_skipped_sampling: int = 0
        self._frames_skipped_backpressure: int = 0
        self._inference_errors: int = 0
        self._consecutive_errors: int = 0
        self._recovery_attempts: int = 0
        self._last_inference_ms: float = 0.0
        self._ema_inference_ms: float = 0.0
        self._latency_window: Deque[float] = deque(maxlen=120)

        self._camera_seen: Dict[str, int] = {}
        self._camera_last_infer_mono: Dict[str, float] = {}
        self._camera_metrics: Dict[str, Dict[str, Any]] = {}

        # Baseline for non-blocking process CPU percentage measurement
        self._last_wall_ts: float = time.perf_counter()
        self._last_cpu_ts: float = time.process_time()
        self._cached_cpu_percent: float = 0.0

    def configure(
        self,
        *,
        sample_every_n_frames: Optional[int] = None,
        max_processing_width: Optional[int] = None,
        max_processing_height: Optional[int] = None,
        min_inference_interval_ms: Optional[float] = None,
        max_inflight_frames: Optional[int] = None,
        consecutive_error_recovery_threshold: Optional[int] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            if sample_every_n_frames is not None:
                self.sample_every_n_frames = max(1, min(30, int(sample_every_n_frames)))
            if max_processing_width is not None:
                self.max_processing_width = max(160, min(1920, int(max_processing_width)))
            if max_processing_height is not None:
                self.max_processing_height = max(120, min(1080, int(max_processing_height)))
            if min_inference_interval_ms is not None:
                self.min_inference_interval_ms = max(0.0, min(5000.0, float(min_inference_interval_ms)))
            if max_inflight_frames is not None:
                self.max_inflight_frames = max(1, min(32, int(max_inflight_frames)))
            if consecutive_error_recovery_threshold is not None:
                self.consecutive_error_recovery_threshold = max(
                    1, min(20, int(consecutive_error_recovery_threshold))
                )
        return self.get_metrics()

    def _ensure_cam_bucket(self, camera_id: str) -> Dict[str, Any]:
        bucket = self._camera_metrics.get(camera_id)
        if bucket is None:
            bucket = {
                "frames_total": 0,
                "frames_analyzed": 0,
                "frames_skipped_sampling": 0,
                "frames_skipped_backpressure": 0,
                "inference_errors": 0,
                "avg_inference_ms": 0.0,
            }
            self._camera_metrics[camera_id] = bucket
        return bucket

    def begin_frame(self, camera_id: str) -> ScheduleDecision:
        """Apply sampling, interval rate-limit, and inflight backpressure admission control."""
        with self._lock:
            self._frames_total += 1
            seen = self._camera_seen.get(camera_id, 0) + 1
            self._camera_seen[camera_id] = seen
            bucket = self._ensure_cam_bucket(camera_id)
            bucket["frames_total"] += 1

            # 1. Configurable frame sampling (process 1st frame, skip N-1 intermediate frames)
            if self.sample_every_n_frames > 1 and ((seen - 1) % self.sample_every_n_frames != 0):
                self._frames_skipped_sampling += 1
                bucket["frames_skipped_sampling"] += 1
                return ScheduleDecision(should_run=False, reason="skipped_sampled")

            # 2. Optional per-camera minimum inference interval
            now_mono = time.perf_counter()
            if self.min_inference_interval_ms > 0.0:
                last_ts = self._camera_last_infer_mono.get(camera_id)
                if last_ts is not None:
                    elapsed_ms = (now_mono - last_ts) * 1000.0
                    if elapsed_ms < self.min_inference_interval_ms:
                        self._frames_skipped_backpressure += 1
                        bucket["frames_skipped_backpressure"] += 1
                        return ScheduleDecision(should_run=False, reason="skipped_backpressure")

            # 3. Bounded inflight concurrency backpressure
            if self._inflight >= self.max_inflight_frames:
                self._frames_skipped_backpressure += 1
                bucket["frames_skipped_backpressure"] += 1
                return ScheduleDecision(should_run=False, reason="skipped_backpressure")

            self._inflight += 1
            self._camera_last_infer_mono[camera_id] = now_mono
            return ScheduleDecision(should_run=True, reason="scheduled")

    def release_slot(self) -> None:
        with self._lock:
            self._inflight = max(0, self._inflight - 1)

    def record_result(
        self,
        *,
        camera_id: str,
        elapsed_ms: float,
        had_error: bool,
    ) -> bool:
        """Update latency/error stats and return True if automatic recovery reload should run."""
        should_recover = False
        with self._lock:
            self._frames_analyzed += 1
            self._last_inference_ms = float(elapsed_ms)
            self._ema_inference_ms = (
                float(elapsed_ms)
                if self._ema_inference_ms == 0.0
                else (0.8 * self._ema_inference_ms + 0.2 * float(elapsed_ms))
            )
            self._latency_window.append(float(elapsed_ms))

            bucket = self._ensure_cam_bucket(camera_id)
            bucket["frames_analyzed"] += 1
            prev_avg = float(bucket["avg_inference_ms"])
            bucket["avg_inference_ms"] = round(
                float(elapsed_ms) if prev_avg == 0.0 else (0.8 * prev_avg + 0.2 * float(elapsed_ms)),
                2,
            )

            if had_error:
                self._inference_errors += 1
                self._consecutive_errors += 1
                bucket["inference_errors"] += 1
                if self._consecutive_errors >= self.consecutive_error_recovery_threshold:
                    self._recovery_attempts += 1
                    self._consecutive_errors = 0
                    should_recover = True
            else:
                self._consecutive_errors = 0

        return should_recover

    def _measure_cpu_percent(self) -> float:
        now_wall = time.perf_counter()
        now_cpu = time.process_time()
        dt_wall = now_wall - self._last_wall_ts
        if dt_wall >= 0.05:
            dt_cpu = max(0.0, now_cpu - self._last_cpu_ts)
            cores = max(1, os.cpu_count() or 1)
            pct = min(100.0, (dt_cpu / (dt_wall * cores)) * 100.0)
            self._cached_cpu_percent = round(pct, 2)
            self._last_wall_ts = now_wall
            self._last_cpu_ts = now_cpu
        return self._cached_cpu_percent

    def get_metrics(self) -> Dict[str, Any]:
        with self._lock:
            latencies = sorted(self._latency_window)
            p95 = 0.0
            if latencies:
                idx = min(len(latencies) - 1, int(0.95 * (len(latencies) - 1)))
                p95 = round(latencies[idx], 2)
            return {
                "sample_every_n_frames": self.sample_every_n_frames,
                "max_processing_width": self.max_processing_width,
                "max_processing_height": self.max_processing_height,
                "min_inference_interval_ms": self.min_inference_interval_ms,
                "max_inflight_frames": self.max_inflight_frames,
                "consecutive_error_recovery_threshold": self.consecutive_error_recovery_threshold,
                "inflight_frames": self._inflight,
                "frames_total": self._frames_total,
                "frames_analyzed": self._frames_analyzed,
                "frames_skipped_sampling": self._frames_skipped_sampling,
                "frames_skipped_backpressure": self._frames_skipped_backpressure,
                "inference_errors": self._inference_errors,
                "recovery_attempts": self._recovery_attempts,
                "last_inference_ms": round(self._last_inference_ms, 2),
                "avg_inference_ms": round(self._ema_inference_ms, 2),
                "p95_inference_ms": p95,
                "cpu_percent": self._measure_cpu_percent(),
                "memory_rss_mb": _get_process_memory_rss_mb(),
                "per_camera": {k: dict(v) for k, v in self._camera_metrics.items()},
            }


performance_monitor = PerformanceMonitor()
