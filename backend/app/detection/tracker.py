"""Temporal multi-person spatial tracker using IoU and Hungarian assignment."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
from typing import Deque, Dict, List, Optional, Tuple

import numpy as np
from scipy.optimize import linear_sum_assignment


@dataclass
class TrackFramePoint:
    """Single temporal observation for a tracked anonymous subject."""

    timestamp: float
    bbox: List[int]
    center_norm: Tuple[float, float]
    hip_y: float
    torso_tilt_deg: float
    speed: float
    vertical_hip_velocity: float
    activity: str
    confidence: float


@dataclass
class TrackState:
    """Persistent anonymous spatial track state across consecutive frames."""

    track_id: int
    bbox: List[int]
    confidence: float
    first_seen_ts: float
    last_seen_ts: float
    frames_seen: int = 1
    missed_frames: int = 0
    velocity: Tuple[float, float] = (0.0, 0.0)
    speed: float = 0.0
    vertical_hip_velocity: float = 0.0
    history: Deque[TrackFramePoint] = field(default_factory=lambda: deque(maxlen=36))

    @property
    def dwell_seconds(self) -> float:
        return round(max(0.0, self.last_seen_ts - self.first_seen_ts), 2)

    def displacement_radius(self, window: int = 15) -> float:
        """Return max spatial spread across recent frames in normalized coords."""
        pts = list(self.history)[-window:]
        if len(pts) < 2:
            return 0.0
        xs = [p.center_norm[0] for p in pts]
        ys = [p.center_norm[1] for p in pts]
        return round(math.hypot(max(xs) - min(xs), max(ys) - min(ys)), 4)

    def hip_drop_delta(self, window: int = 8) -> float:
        """Return maximum downward hip change within recent frames (positive = dropped lower)."""
        pts = list(self.history)[-window:]
        if len(pts) < 2:
            return 0.0
        min_prev_hip_y = min(p.hip_y for p in pts[:-1])
        return round(pts[-1].hip_y - min_prev_hip_y, 4)


def compute_iou(box_a: List[int], box_b: List[int]) -> float:
    """Compute intersection-over-union between two [x1, y1, x2, y2] boxes."""
    x1 = max(box_a[0], box_b[0])
    y1 = max(box_a[1], box_b[1])
    x2 = min(box_a[2], box_b[2])
    y2 = min(box_a[3], box_b[3])

    inter_w = max(0, x2 - x1)
    inter_h = max(0, y2 - y1)
    inter_area = inter_w * inter_h
    if inter_area <= 0:
        return 0.0

    area_a = max(1, (box_a[2] - box_a[0]) * (box_a[3] - box_a[1]))
    area_b = max(1, (box_b[2] - box_b[0]) * (box_b[3] - box_b[1]))
    return inter_area / float(area_a + area_b - inter_area)


class MultiPersonTracker:
    """ByteTrack-inspired anonymous spatial tracker (no biometric or facial ID)."""

    def __init__(
        self,
        iou_threshold: float = 0.25,
        max_center_dist_norm: float = 0.25,
        max_missed_frames: int = 12,
    ) -> None:
        self.iou_threshold = iou_threshold
        self.max_center_dist_norm = max_center_dist_norm
        self.max_missed_frames = max_missed_frames
        self._next_id = 1
        self._tracks: Dict[int, TrackState] = {}

    def reset(self) -> None:
        """Clear all active tracks and reset ID counter."""
        self._tracks.clear()
        self._next_id = 1

    def active_tracks(self) -> List[TrackState]:
        return list(self._tracks.values())

    def update(
        self,
        observations: List[Dict],
        now_ts: float,
    ) -> List[TrackState]:
        """Match incoming detections to existing tracks and maintain temporal histories."""
        existing_ids = list(self._tracks.keys())
        matched_obs: Dict[int, int] = {}  # obs_idx -> track_id
        matched_tracks: set[int] = set()

        if existing_ids and observations:
            cost = np.full((len(existing_ids), len(observations)), 1e6, dtype=np.float64)
            for r, tid in enumerate(existing_ids):
                tr = self._tracks[tid]
                prev_center = tr.history[-1].center_norm if tr.history else (0.5, 0.5)
                for c, obs in enumerate(observations):
                    iou = compute_iou(tr.bbox, obs["bbox"])
                    obs_center = obs["center_norm"]
                    dist = math.hypot(obs_center[0] - prev_center[0], obs_center[1] - prev_center[1])
                    if iou >= self.iou_threshold or dist <= self.max_center_dist_norm:
                        cost[r, c] = (1.0 - iou) * 0.65 + min(1.0, dist / max(1e-4, self.max_center_dist_norm)) * 0.35

            row_idx, col_idx = linear_sum_assignment(cost)
            for r, c in zip(row_idx, col_idx):
                if cost[r, c] < 1.0:
                    tid = existing_ids[r]
                    matched_obs[c] = tid
                    matched_tracks.add(tid)

        # Increment missed count for unmatched tracks and prune stale ones
        for tid in existing_ids:
            if tid not in matched_tracks:
                self._tracks[tid].missed_frames += 1
                if self._tracks[tid].missed_frames > self.max_missed_frames:
                    del self._tracks[tid]

        ordered_results: List[TrackState] = []
        for idx, obs in enumerate(observations):
            tid = matched_obs.get(idx)
            center = obs["center_norm"]
            hip_y = float(obs.get("hip_y", center[1]))
            tilt = float(obs.get("torso_tilt_deg", 0.0))
            activity = str(obs.get("activity", "standing"))
            conf = float(obs.get("confidence", 0.0))

            if tid is None:
                tid = self._next_id
                self._next_id += 1
                tr = TrackState(
                    track_id=tid,
                    bbox=list(obs["bbox"]),
                    confidence=conf,
                    first_seen_ts=now_ts,
                    last_seen_ts=now_ts,
                    frames_seen=1,
                    missed_frames=0,
                )
                self._tracks[tid] = tr
                vx, vy, speed, vert_vel = 0.0, 0.0, 0.0, 0.0
            else:
                tr = self._tracks[tid]
                prev_pt = tr.history[-1] if tr.history else None
                dt = max(1e-3, now_ts - tr.last_seen_ts)
                if prev_pt is not None and dt <= 2.5:
                    vx = round((center[0] - prev_pt.center_norm[0]) / dt, 4)
                    vy = round((center[1] - prev_pt.center_norm[1]) / dt, 4)
                    speed = round(math.hypot(vx, vy), 4)
                    vert_vel = round((hip_y - prev_pt.hip_y) / dt, 4)
                else:
                    vx, vy, speed, vert_vel = 0.0, 0.0, 0.0, 0.0

                tr.bbox = list(obs["bbox"])
                tr.confidence = conf
                tr.last_seen_ts = now_ts
                tr.frames_seen += 1
                tr.missed_frames = 0
                tr.velocity = (vx, vy)
                tr.speed = speed
                tr.vertical_hip_velocity = vert_vel

            tr.history.append(
                TrackFramePoint(
                    timestamp=now_ts,
                    bbox=list(obs["bbox"]),
                    center_norm=center,
                    hip_y=hip_y,
                    torso_tilt_deg=tilt,
                    speed=speed,
                    vertical_hip_velocity=vert_vel,
                    activity=activity,
                    confidence=conf,
                )
            )
            ordered_results.append(tr)

        return ordered_results
