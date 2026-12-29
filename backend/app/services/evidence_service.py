"""Consent-gated incident snapshot evidence, retention purge, and timeline management."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import logging
from pathlib import Path
from typing import Optional, Tuple
import uuid

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
import app.database.session as db_session
from app.database.models import (
    ConsentRecord,
    EvidencePolicy,
    IncidentEvidence,
    IncidentTimelineEntry,
)

logger = logging.getLogger(__name__)


class EvidenceService:
    """Manages consent-based incident snapshots, retention policy, and incident timelines."""

    def get_or_create_policy(self, db: Session) -> EvidencePolicy:
        policy = db.scalar(select(EvidencePolicy).order_by(EvidencePolicy.id))
        if policy is None:
            policy = EvidencePolicy(
                snapshot_capture_enabled=False,
                retention_days=30,
                auto_purge_enabled=True,
            )
            db.add(policy)
            db.commit()
            db.refresh(policy)
        if get_settings().is_ephemeral_filesystem and policy.snapshot_capture_enabled:
            policy.snapshot_capture_enabled = False
            db.commit()
            db.refresh(policy)
        return policy

    def update_policy(
        self,
        db: Session,
        snapshot_capture_enabled: Optional[bool] = None,
        retention_days: Optional[int] = None,
        auto_purge_enabled: Optional[bool] = None,
    ) -> EvidencePolicy:
        policy = self.get_or_create_policy(db)
        if snapshot_capture_enabled is True and get_settings().is_ephemeral_filesystem:
            raise ValueError(
                "Local disk snapshot capture is disabled on ephemeral filesystems until external object storage is configured."
            )
        if snapshot_capture_enabled is not None:
            policy.snapshot_capture_enabled = bool(snapshot_capture_enabled)
        if retention_days is not None:
            policy.retention_days = max(1, min(3650, int(retention_days)))
        if auto_purge_enabled is not None:
            policy.auto_purge_enabled = bool(auto_purge_enabled)
        db.commit()
        db.refresh(policy)
        return policy

    def set_consent(self, db: Session, purpose: str, granted: bool) -> Optional[ConsentRecord]:
        record = db.scalar(select(ConsentRecord).where(ConsentRecord.purpose == purpose))
        if record is None:
            return None
        now = datetime.now(timezone.utc)
        record.granted = bool(granted)
        if granted:
            record.granted_at = now
        else:
            record.revoked_at = now
        db.commit()
        db.refresh(record)
        return record

    def record_timeline(
        self,
        db: Session,
        incident_id: int,
        action: str,
        actor: str,
        note: str,
    ) -> IncidentTimelineEntry:
        entry = IncidentTimelineEntry(
            incident_id=incident_id,
            action=action,
            actor=actor,
            note=note,
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry

    def capture_snapshot_if_consented(
        self,
        incident_id: Optional[int],
        frame_bgr: Optional[np.ndarray],
    ) -> Optional[IncidentEvidence]:
        """Store a single still snapshot ONLY when both explicit consent and policy enable it."""
        if incident_id is None or frame_bgr is None or frame_bgr.size == 0:
            return None

        settings = get_settings()
        if settings.is_ephemeral_filesystem:
            return None
        if settings.privacy_continuous_recording:
            logger.warning("Continuous recording disabled by privacy-first policy.")

        try:
            with db_session.SessionLocal() as db:
                consent = db.scalar(
                    select(ConsentRecord).where(ConsentRecord.purpose == "incident_snapshots")
                )
                policy = self.get_or_create_policy(db)

                if consent is None or not consent.granted or not policy.snapshot_capture_enabled:
                    return None

                ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                if not ok:
                    return None
                raw_bytes = buf.tobytes()
                sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

                evidence_dir = settings.resolved_evidence_dir
                filename = f"incident_{incident_id}_{uuid.uuid4().hex[:10]}.jpg"
                target_path = (evidence_dir / filename).resolve()
                if not target_path.is_relative_to(evidence_dir.resolve()):
                    raise ValueError("Resolved evidence path escaped root directory.")

                target_path.write_bytes(raw_bytes)

                ev = IncidentEvidence(
                    incident_id=incident_id,
                    consent_id=consent.id,
                    file_path=filename,
                    mime_type="image/jpeg",
                    file_size_bytes=len(raw_bytes),
                    sha256_hash=sha256_hex,
                    purpose="incident_snapshots",
                )
                db.add(ev)
                db.add(
                    IncidentTimelineEntry(
                        incident_id=incident_id,
                        action="snapshot_captured",
                        actor="system",
                        note=f"Consent-verified single snapshot captured ({len(raw_bytes)} bytes).",
                    )
                )
                db.commit()
                db.refresh(ev)
                return ev
        except Exception as exc:
            logger.warning("Evidence snapshot capture skipped: %s", exc)
            return None

    def get_safe_evidence_file(
        self, db: Session, evidence_id: int
    ) -> Optional[Tuple[IncidentEvidence, Path]]:
        """Validate evidence record and ensure file resolves strictly inside evidence_dir."""
        ev = db.get(IncidentEvidence, evidence_id)
        if ev is None:
            return None
        evidence_dir = get_settings().resolved_evidence_dir.resolve()
        candidate = (evidence_dir / Path(ev.file_path).name).resolve()
        if not candidate.is_relative_to(evidence_dir) or not candidate.exists():
            return None
        return ev, candidate

    def delete_evidence(self, db: Session, evidence_id: int) -> bool:
        ev = db.get(IncidentEvidence, evidence_id)
        if ev is None:
            return False
        evidence_dir = get_settings().resolved_evidence_dir.resolve()
        candidate = (evidence_dir / Path(ev.file_path).name).resolve()
        if candidate.is_relative_to(evidence_dir) and candidate.exists():
            candidate.unlink(missing_ok=True)
        inc_id = ev.incident_id
        db.delete(ev)
        db.add(
            IncidentTimelineEntry(
                incident_id=inc_id,
                action="evidence_deleted",
                actor="local_operator",
                note=f"Evidence item #{evidence_id} securely deleted.",
            )
        )
        db.commit()
        return True

    def purge_expired_evidence(self, db: Session, override_days: Optional[int] = None) -> int:
        policy = self.get_or_create_policy(db)
        days = override_days if override_days is not None else policy.retention_days
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(0, int(days)))
        expired = db.scalars(
            select(IncidentEvidence).where(IncidentEvidence.created_at <= cutoff)
        ).all()
        evidence_dir = get_settings().resolved_evidence_dir.resolve()
        count = 0
        for ev in expired:
            candidate = (evidence_dir / Path(ev.file_path).name).resolve()
            if candidate.is_relative_to(evidence_dir) and candidate.exists():
                candidate.unlink(missing_ok=True)
            db.delete(ev)
            count += 1
        db.commit()
        return count


evidence_service = EvidenceService()
