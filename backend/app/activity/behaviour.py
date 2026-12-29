"""Temporal behaviour & anomaly detection engine (fall candidates, loitering, zones, anomalies)."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import logging
import math
import threading
from typing import Any, Deque, Dict, List, Literal, Optional, Tuple

import numpy as np
from sklearn.ensemble import IsolationForest

import app.database.session as db_session
from app.database.models import DetectionEvent, IncidentTimelineEntry, SafetyIncident
from app.detection.tracker import TrackState
from app.services.evidence_service import evidence_service
from app.services.notification_service import notification_service

logger = logging.getLogger(__name__)

RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]

DEFAULT_RESTRICTED_POLYGON: List[List[float]] = [
    [0.62, 0.15],
    [0.96, 0.15],
    [0.96, 0.92],
    [0.62, 0.92],
]


def point_in_polygon(x: float, y: float, polygon: List[List[float]]) -> bool:
    """Ray-casting point-in-polygon check over normalized [0, 1] coordinates."""
    if len(polygon) < 3:
        return False
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = float(polygon[i][0]), float(polygon[i][1])
        xj, yj = float(polygon[j][0]), float(polygon[j][1])
        intersect = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) if abs(yj - yi) > 1e-9 else 1e-9) + xi
        )
        if intersect:
            inside = not inside
        j = i
    return inside


def risk_to_severity(risk: RiskLevel) -> str:
    """Map behaviour risk level (LOW/MEDIUM/HIGH) to DB severity string."""
    if risk == "HIGH":
        return "critical"
    if risk == "MEDIUM":
        return "warning"
    return "info"


@dataclass
class BehaviourConfig:
    """Configurable rules and thresholds for temporal behaviour analysis."""

    fall_detection_enabled: bool = True
    loitering_detection_enabled: bool = True
    restricted_zone_enabled: bool = True
    unusual_movement_enabled: bool = True
    restricted_zone_polygon: List[List[float]] = field(
        default_factory=lambda: [list(pt) for pt in DEFAULT_RESTRICTED_POLYGON]
    )
    loitering_duration_seconds: float = 8.0
    min_consecutive_frames: int = 3
    event_confidence_threshold: float = 0.55
    fall_confidence_threshold: float = 0.65
    cooldown_seconds: float = 10.0
    unusual_speed_threshold: float = 0.42

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BehaviourEvent:
    """Structured temporal behaviour event with explicit candidate/verification flags."""

    event_type: str
    risk_level: RiskLevel
    confidence: float
    timestamp: str
    camera_id: str
    track_id: int
    summary: str
    is_candidate: bool
    requires_verification: bool
    consecutive_frames: int
    incident_id: Optional[int] = None
    evidence_id: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class TemporalAnomalyModel:
    """IsolationForest trained on synthetic baseline normal motion vectors."""

    def __init__(self) -> None:
        rng = np.random.default_rng(42)
        # Features: [mean_speed, speed_std, max_vert_vel, tilt_std, activity_switches]
        normal_samples = np.column_stack(
            [
                rng.uniform(0.0, 0.22, size=240),
                rng.uniform(0.0, 0.08, size=240),
                rng.uniform(-0.08, 0.12, size=240),
                rng.uniform(0.0, 9.0, size=240),
                rng.integers(0, 2, size=240).astype(float),
            ]
        )
        self._model = IsolationForest(contamination=0.05, random_state=42, n_estimators=60)
        self._model.fit(normal_samples)

    def score_track(self, track: TrackState) -> Tuple[bool, float]:
        """Evaluate temporal motion window for statistical abnormality."""
        pts = list(track.history)[-10:]
        if len(pts) < 4:
            return False, 0.0

        speeds = np.array([p.speed for p in pts], dtype=np.float64)
        tilts = np.array([p.torso_tilt_deg for p in pts], dtype=np.float64)
        vert_vels = np.array([abs(p.vertical_hip_velocity) for p in pts], dtype=np.float64)
        switches = sum(1 for i in range(1, len(pts)) if pts[i].activity != pts[i - 1].activity)

        vec = np.array(
            [
                [
                    float(np.mean(speeds)),
                    float(np.std(speeds)),
                    float(np.max(vert_vels)),
                    float(np.std(tilts)),
                    float(switches),
                ]
            ],
            dtype=np.float64,
        )
        pred = int(self._model.predict(vec)[0])  # -1 = anomaly, 1 = normal
        raw_score = float(self._model.decision_function(vec)[0])
        return pred == -1, round(raw_score, 4)


class BehaviourAnalysisEngine:
    """Multi-frame temporal behaviour engine with cooldown and SQLite incident persistence."""

    def __init__(self, config: Optional[BehaviourConfig] = None) -> None:
        self._lock = threading.RLock()
        self.config = config or BehaviourConfig()
        self._anomaly_model = TemporalAnomalyModel()
        self._streaks: Dict[Tuple[str, str, int], int] = {}
        self._cooldowns: Dict[Tuple[str, int, str], float] = {}
        self._recent_events: Deque[Dict[str, Any]] = deque(maxlen=50)

    def get_config(self) -> Dict[str, Any]:
        with self._lock:
            return self.config.to_dict()

    def update_config(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            for key, value in updates.items():
                if value is not None and hasattr(self.config, key):
                    if key == "restricted_zone_polygon":
                        cleaned = [[float(p[0]), float(p[1])] for p in value if len(p) >= 2]
                        if len(cleaned) >= 3:
                            self.config.restricted_zone_polygon = cleaned
                    else:
                        setattr(self.config, key, value)
            return self.config.to_dict()

    def get_recent_events(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._recent_events)[-limit:][::-1]

    def reset_state(self) -> None:
        """Reset transient frame streaks and cooldown timers."""
        with self._lock:
            self._streaks.clear()
            self._cooldowns.clear()
            self._recent_events.clear()
        notification_service.reset_cooldowns()

    def _update_streak(self, camera_id: str, event_type: str, track_id: int, active: bool) -> int:
        key = (camera_id, event_type, track_id)
        if active:
            self._streaks[key] = self._streaks.get(key, 0) + 1
        else:
            self._streaks[key] = 0
        return self._streaks[key]

    def _can_emit(self, event_type: str, track_id: int, camera_id: str, now_ts: float) -> bool:
        key = (event_type, track_id, camera_id)
        last = self._cooldowns.get(key)
        if last is not None and (now_ts - last) < self.config.cooldown_seconds:
            return False
        self._cooldowns[key] = now_ts
        return True

    def _persist_event(
        self,
        ev: BehaviourEvent,
        session_id: Optional[int],
        profile_slug: str,
        person_count: int,
    ) -> Optional[int]:
        """Persist verified behaviour event & safety incident in SQLite (no video stored)."""
        try:
            with db_session.SessionLocal() as db:
                db_event = DetectionEvent(
                    session_id=session_id,
                    profile_slug=profile_slug,
                    event_type=ev.event_type,
                    category="behaviour",
                    severity=risk_to_severity(ev.risk_level),
                    title=ev.event_type.replace("_", " ").title(),
                    description=ev.summary,
                    person_count=person_count,
                    objects_json=[{"label": "person", "confidence": ev.confidence}],
                    confidence=ev.confidence,
                    metadata_json={
                        "risk_level": ev.risk_level,
                        "camera_id": ev.camera_id,
                        "track_id": ev.track_id,
                        "is_candidate": ev.is_candidate,
                        "requires_verification": ev.requires_verification,
                        "consecutive_frames": ev.consecutive_frames,
                        **ev.metadata,
                    },
                    dedup_key=f"{ev.event_type}:{ev.track_id}:{ev.camera_id}",
                )
                db.add(db_event)
                db.flush()

                incident = SafetyIncident(
                    session_id=session_id,
                    event_id=db_event.id,
                    profile_slug=profile_slug,
                    incident_type=ev.event_type,
                    severity=ev.risk_level,
                    status="open",
                    summary=ev.summary,
                    requires_verification=ev.requires_verification,
                )
                db.add(incident)
                db.flush()
                db.add(
                    IncidentTimelineEntry(
                        incident_id=incident.id,
                        action="incident_created",
                        actor="behaviour_engine",
                        note=ev.summary,
                    )
                )
                db.commit()
                db.refresh(incident)
                return incident.id
        except Exception as exc:
            logger.warning("Failed to persist behaviour incident: %s", exc)
            return None

    def evaluate(
        self,
        tracks: List[TrackState],
        postures_by_track: Dict[int, Dict[str, Any]],
        now_ts: float,
        session_id: Optional[int],
        profile_slug: str,
        camera_id: str,
        frame_bgr: Optional[np.ndarray] = None,
    ) -> Tuple[List[BehaviourEvent], Dict[int, Dict[str, Any]]]:
        """Evaluate temporal behaviours across consecutive tracked observations."""
        with self._lock:
            emitted: List[BehaviourEvent] = []
            track_annotations: Dict[int, Dict[str, Any]] = {}
            min_frames = max(1, int(self.config.min_consecutive_frames))
            iso_now = datetime.now(timezone.utc).isoformat()

            for tr in tracks:
                posture = postures_by_track.get(tr.track_id, {})
                pts = list(tr.history)
                tilt = float(posture.get("torso_tilt_deg", 0.0))
                aspect = float(posture.get("bbox_aspect_ratio", 0.5))
                hip_y = float(posture.get("hip_center_y", 0.5))
                cx, cy = pts[-1].center_norm if pts else (0.5, 0.5)

                # Foot / lower anchor for restricted-zone polygon test
                bottom_y = min(0.99, cy + (tr.bbox[3] - tr.bbox[1]) * 0.0005)
                in_zone = False
                if self.config.restricted_zone_enabled:
                    in_zone = point_in_polygon(cx, hip_y, self.config.restricted_zone_polygon) or point_in_polygon(
                        cx, bottom_y, self.config.restricted_zone_polygon
                    )

                # 1. Temporal Fall Candidate (requires multi-frame drop + horizontal collapse)
                fall_cond = False
                fall_conf = 0.0
                if self.config.fall_detection_enabled and len(pts) >= 2:
                    hip_drop = tr.hip_drop_delta(window=8)
                    max_down_vel = max(p.vertical_hip_velocity for p in pts[-6:])
                    horizontal_pose = tilt >= 60.0 or (aspect >= 1.35 and hip_y >= 0.58)
                    rapid_drop = hip_drop >= 0.12 or max_down_vel >= 0.30
                    if horizontal_pose and (rapid_drop or (tilt >= 68.0 and hip_y >= 0.62)):
                        fall_cond = True
                        fall_conf = round(
                            min(0.96, 0.55 + (0.20 if tilt >= 65.0 else 0.10) + (0.18 if rapid_drop else 0.05)),
                            3,
                        )
                fall_streak = self._update_streak(camera_id, "fall_like_candidate", tr.track_id, fall_cond)

                # 2. Restricted-Zone Monitoring (polygon + multi-frame check)
                zone_streak = self._update_streak(camera_id, "restricted_zone_breach", tr.track_id, in_zone)
                zone_conf = round(min(0.95, max(tr.confidence, 0.78)), 3)

                # 3. Loitering Detection (persistent track dwell + limited travel radius)
                loiter_cond = False
                loiter_conf = 0.0
                disp_radius = tr.displacement_radius(window=15)
                if self.config.loitering_detection_enabled and tr.frames_seen >= min_frames:
                    if tr.dwell_seconds >= self.config.loitering_duration_seconds and disp_radius <= 0.25:
                        loiter_cond = True
                        overtime = tr.dwell_seconds / max(1.0, self.config.loitering_duration_seconds)
                        loiter_conf = round(min(0.95, 0.60 + min(0.30, (overtime - 1.0) * 0.25)), 3)
                loiter_streak = self._update_streak(camera_id, "loitering_detected", tr.track_id, loiter_cond)

                # 4. Unusual Movement Detection (IsolationForest + erratic motion streak)
                is_anom, anom_score = (False, 0.0)
                unusual_cond = False
                unusual_conf = 0.0
                if self.config.unusual_movement_enabled and len(pts) >= 4:
                    is_anom, anom_score = self._anomaly_model.score_track(tr)
                    recent_max_speed = max(p.speed for p in pts[-5:])
                    if (is_anom and anom_score < -0.02) or recent_max_speed >= self.config.unusual_speed_threshold:
                        unusual_cond = True
                        unusual_conf = round(
                            min(0.92, 0.58 + (0.18 if is_anom else 0.0) + min(0.16, recent_max_speed * 0.2)),
                            3,
                        )
                unusual_streak = self._update_streak(camera_id, "unusual_movement", tr.track_id, unusual_cond)

                # Track-level risk level & flags
                risk_level: RiskLevel = "LOW"
                if fall_streak >= min_frames or (zone_streak >= min_frames and loiter_streak >= min_frames):
                    risk_level = "HIGH"
                elif zone_streak >= min_frames or unusual_streak >= min_frames or loiter_streak >= min_frames:
                    risk_level = "MEDIUM"

                track_annotations[tr.track_id] = {
                    "in_restricted_zone": in_zone,
                    "is_anomalous": unusual_streak >= min_frames,
                    "anomaly_score": anom_score,
                    "is_fall_candidate": fall_streak >= min_frames,
                    "is_loitering": loiter_streak >= min_frames,
                    "risk_level": risk_level,
                    "dwell_seconds": tr.dwell_seconds,
                }

                # Candidate events to verify & persist with cooldown
                candidates: List[BehaviourEvent] = []
                if (
                    fall_streak >= min_frames
                    and fall_conf >= self.config.fall_confidence_threshold
                ):
                    candidates.append(
                        BehaviourEvent(
                            event_type="fall_like_candidate",
                            risk_level="HIGH",
                            confidence=fall_conf,
                            timestamp=iso_now,
                            camera_id=camera_id,
                            track_id=tr.track_id,
                            summary=(
                                f"Subject #{tr.track_id} exhibited fall-like downward hip motion "
                                f"and horizontal posture across {fall_streak} consecutive frames "
                                "(candidate requiring human verification)."
                            ),
                            is_candidate=True,
                            requires_verification=True,
                            consecutive_frames=fall_streak,
                            metadata={"torso_tilt_deg": tilt, "hip_drop_delta": tr.hip_drop_delta()},
                        )
                    )

                if (
                    zone_streak >= min_frames
                    and zone_conf >= self.config.event_confidence_threshold
                ):
                    z_risk: RiskLevel = "HIGH" if loiter_cond else "MEDIUM"
                    candidates.append(
                        BehaviourEvent(
                            event_type="restricted_zone_breach",
                            risk_level=z_risk,
                            confidence=zone_conf,
                            timestamp=iso_now,
                            camera_id=camera_id,
                            track_id=tr.track_id,
                            summary=(
                                f"Subject #{tr.track_id} entered configured restricted polygon zone "
                                f"over {zone_streak} consecutive frames."
                            ),
                            is_candidate=False,
                            requires_verification=True,
                            consecutive_frames=zone_streak,
                            metadata={"dwell_seconds": tr.dwell_seconds},
                        )
                    )

                if (
                    loiter_streak >= min_frames
                    and loiter_conf >= self.config.event_confidence_threshold
                ):
                    l_risk: RiskLevel = "HIGH" if in_zone else "MEDIUM"
                    candidates.append(
                        BehaviourEvent(
                            event_type="loitering_detected",
                            risk_level=l_risk,
                            confidence=loiter_conf,
                            timestamp=iso_now,
                            camera_id=camera_id,
                            track_id=tr.track_id,
                            summary=(
                                f"Subject #{tr.track_id} lingered for {tr.dwell_seconds:.1f}s "
                                f"(threshold {self.config.loitering_duration_seconds:.1f}s, "
                                f"spread {disp_radius:.2f})."
                            ),
                            is_candidate=True,
                            requires_verification=True,
                            consecutive_frames=loiter_streak,
                            metadata={"dwell_seconds": tr.dwell_seconds, "displacement_radius": disp_radius},
                        )
                    )

                if (
                    unusual_streak >= min_frames
                    and unusual_conf >= self.config.event_confidence_threshold
                ):
                    u_risk: RiskLevel = "HIGH" if (is_anom and tr.speed >= self.config.unusual_speed_threshold) else "MEDIUM"
                    candidates.append(
                        BehaviourEvent(
                            event_type="unusual_movement",
                            risk_level=u_risk,
                            confidence=unusual_conf,
                            timestamp=iso_now,
                            camera_id=camera_id,
                            track_id=tr.track_id,
                            summary=(
                                f"Subject #{tr.track_id} showed unusual temporal movement pattern "
                                f"over {unusual_streak} frames (candidate requiring verification)."
                            ),
                            is_candidate=True,
                            requires_verification=True,
                            consecutive_frames=unusual_streak,
                            metadata={"anomaly_score": anom_score, "speed": tr.speed},
                        )
                    )

                for cand in candidates:
                    if self._can_emit(cand.event_type, cand.track_id, camera_id, now_ts):
                        incident_id = self._persist_event(
                            cand,
                            session_id=session_id,
                            profile_slug=profile_slug,
                            person_count=len(tracks),
                        )
                        evidence_item = evidence_service.capture_snapshot_if_consented(
                            incident_id=incident_id,
                            frame_bgr=frame_bgr,
                        )
                        dispatched_alert = notification_service.dispatch_verified_alert(
                            incident_id=incident_id,
                            session_id=session_id,
                            camera_id=cand.camera_id,
                            event_type=cand.event_type,
                            severity=cand.risk_level,
                            title=cand.event_type.replace("_", " ").title(),
                            message=cand.summary,
                            confidence=cand.confidence,
                            track_id=cand.track_id,
                        )
                        cand.incident_id = incident_id
                        if evidence_item is not None:
                            cand.evidence_id = evidence_item.id
                        if dispatched_alert is not None:
                            cand.metadata["dispatched_alert"] = dispatched_alert
                        cand_dict = cand.to_dict()
                        if dispatched_alert is not None:
                            cand_dict["dispatched_alert"] = dispatched_alert
                        self._recent_events.append(cand_dict)
                        emitted.append(cand)

            return emitted, track_annotations
