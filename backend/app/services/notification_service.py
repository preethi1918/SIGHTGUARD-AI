"""Intelligent alert routing, cooldown deduplication, and notification persistence."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import threading
import time
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.database.session as db_session
from app.database.models import AlertNotification, NotificationSetting, SafetyIncident

logger = logging.getLogger(__name__)

SEVERITY_ORDER = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}


class NotificationService:
    """Routes verified behaviour incidents into deduplicated, configurable alerts."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cooldowns: Dict[str, float] = {}

    def reset_cooldowns(self) -> None:
        with self._lock:
            self._cooldowns.clear()

    def get_or_create_settings(self, db: Session) -> NotificationSetting:
        setting = db.scalar(select(NotificationSetting).order_by(NotificationSetting.id))
        if setting is None:
            setting = NotificationSetting(
                enabled=True,
                browser_notifications_enabled=False,
                sound_enabled=True,
                min_severity="LOW",
                cooldown_seconds=15.0,
                muted_cameras_json=[],
                camera_routes_json={},
            )
            db.add(setting)
            db.commit()
            db.refresh(setting)
        return setting

    def update_settings(self, db: Session, updates: Dict[str, Any]) -> NotificationSetting:
        setting = self.get_or_create_settings(db)
        for field_name in (
            "enabled",
            "browser_notifications_enabled",
            "sound_enabled",
            "min_severity",
            "cooldown_seconds",
            "muted_cameras_json",
            "camera_routes_json",
        ):
            if field_name in updates and updates[field_name] is not None:
                val = updates[field_name]
                if field_name == "min_severity":
                    val = str(val).upper()
                    if val not in SEVERITY_ORDER:
                        val = "LOW"
                setattr(setting, field_name, val)
        db.commit()
        db.refresh(setting)
        return setting

    def dispatch_verified_alert(
        self,
        *,
        incident_id: Optional[int],
        session_id: Optional[int],
        camera_id: str,
        event_type: str,
        severity: str,
        title: str,
        message: str,
        confidence: float,
        track_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Dispatch an alert ONLY for a verified behaviour event, applying routing and cooldown."""
        sev = severity.upper()
        if sev not in SEVERITY_ORDER:
            sev = "MEDIUM"

        try:
            with db_session.SessionLocal() as db:
                cfg = self.get_or_create_settings(db)
                if not cfg.enabled:
                    return None

                muted = set(cfg.muted_cameras_json or [])
                if camera_id in muted:
                    return None

                route_cfg = (cfg.camera_routes_json or {}).get(camera_id, {})
                min_sev = str(route_cfg.get("min_severity") or cfg.min_severity or "LOW").upper()
                if SEVERITY_ORDER.get(sev, 1) < SEVERITY_ORDER.get(min_sev, 1):
                    return None

                dedup_key = f"{camera_id}:{event_type}:{sev}:{track_id if track_id is not None else 'all'}"
                now_mono = time.monotonic()
                with self._lock:
                    last_ts = self._cooldowns.get(dedup_key)
                    if last_ts is not None and (now_mono - last_ts) < max(0.0, float(cfg.cooldown_seconds)):
                        return None
                    self._cooldowns[dedup_key] = now_mono

                channels: List[str] = ["in_app"]
                custom_channels = route_cfg.get("channels")
                if isinstance(custom_channels, list) and custom_channels:
                    channels = [str(c) for c in custom_channels]
                else:
                    if cfg.browser_notifications_enabled:
                        channels.append("browser_push")
                    if cfg.sound_enabled:
                        channels.append("sound_chime")

                record = AlertNotification(
                    incident_id=incident_id,
                    session_id=session_id,
                    camera_id=camera_id,
                    event_type=event_type,
                    severity=sev,
                    title=title,
                    message=message,
                    confidence=confidence,
                    channels_json=channels,
                    dedup_key=dedup_key,
                    status="unread",
                )
                db.add(record)
                db.commit()
                db.refresh(record)

                return {
                    "id": record.id,
                    "incident_id": record.incident_id,
                    "session_id": record.session_id,
                    "camera_id": record.camera_id,
                    "event_type": record.event_type,
                    "severity": record.severity,
                    "title": record.title,
                    "message": record.message,
                    "confidence": record.confidence,
                    "channels": record.channels_json,
                    "status": record.status,
                    "created_at": record.created_at.isoformat(),
                }
        except Exception as exc:
            logger.warning("Alert dispatch failed: %s", exc)
            return None

    def list_notifications(
        self,
        db: Session,
        severity: Optional[str] = None,
        status: Optional[str] = None,
        camera_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[AlertNotification]:
        stmt = select(AlertNotification).order_by(
            AlertNotification.created_at.desc(), AlertNotification.id.desc()
        )
        if severity:
            stmt = stmt.where(AlertNotification.severity == severity.upper())
        if status:
            stmt = stmt.where(AlertNotification.status == status)
        if camera_id:
            stmt = stmt.where(AlertNotification.camera_id == camera_id)
        return list(db.scalars(stmt.limit(limit)).all())

    def unread_count(self, db: Session) -> int:
        val = db.scalar(
            select(func.count(AlertNotification.id)).where(AlertNotification.status == "unread")
        )
        return int(val or 0)

    def acknowledge(
        self, db: Session, notification_id: int, actor: str = "local_operator"
    ) -> Optional[AlertNotification]:
        row = db.get(AlertNotification, notification_id)
        if row is None:
            return None
        row.status = "acknowledged"
        row.acknowledged_by = actor
        row.acknowledged_at = datetime.now(timezone.utc)
        if row.incident_id:
            inc = db.get(SafetyIncident, row.incident_id)
            if inc is not None and inc.status == "open":
                inc.status = "acknowledged"
                inc.acknowledged_by = actor
        db.commit()
        db.refresh(row)
        return row

    def resolve(self, db: Session, notification_id: int) -> Optional[AlertNotification]:
        row = db.get(AlertNotification, notification_id)
        if row is None:
            return None
        now = datetime.now(timezone.utc)
        row.status = "resolved"
        row.resolved_at = now
        if row.incident_id:
            inc = db.get(SafetyIncident, row.incident_id)
            if inc is not None and inc.status != "resolved":
                inc.status = "resolved"
                inc.resolved_at = now
        db.commit()
        db.refresh(row)
        return row

    def mark_all_read(self, db: Session) -> int:
        rows = db.scalars(select(AlertNotification).where(AlertNotification.status == "unread")).all()
        for r in rows:
            r.status = "read"
        db.commit()
        return len(rows)


notification_service = NotificationService()
