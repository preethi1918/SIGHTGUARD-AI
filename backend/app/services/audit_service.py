"""Security audit logging, data retention policies, safe archival, and DB statistics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

import app.database.session as db_session
from app.database.models import (
    AlertNotification,
    ArchivedIncident,
    AuditLog,
    DataRetentionPolicy,
    DetectionEvent,
    IncidentEvidence,
    MonitoringSession,
    RegisteredCamera,
    RevokedToken,
    SafetyIncident,
    User,
)
from app.services.evidence_service import evidence_service


class AuditService:
    """Service for recording audit logs, managing retention rules, and archiving safely."""

    def log_action(
        self,
        db: Session,
        *,
        category: str,
        action: str,
        actor_username: str,
        resource_type: str,
        resource_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        actor_user_id: Optional[int] = None,
        commit: bool = True,
    ) -> AuditLog:
        entry = AuditLog(
            category=category,
            action=action,
            actor_user_id=actor_user_id,
            actor_username=actor_username or "system",
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            details_json=details or {},
        )
        db.add(entry)
        if commit:
            db.commit()
            db.refresh(entry)
        return entry

    def list_logs(
        self,
        db: Session,
        *,
        category: Optional[str] = None,
        actor: Optional[str] = None,
        resource_type: Optional[str] = None,
        resource_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[AuditLog]:
        stmt = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        if category:
            stmt = stmt.where(AuditLog.category == category)
        if actor:
            stmt = stmt.where(AuditLog.actor_username == actor)
        if resource_type:
            stmt = stmt.where(AuditLog.resource_type == resource_type)
        if resource_id:
            stmt = stmt.where(AuditLog.resource_id == resource_id)
        return list(db.scalars(stmt.limit(limit)).all())

    def get_or_create_retention_policy(self, db: Session) -> DataRetentionPolicy:
        row = db.scalar(select(DataRetentionPolicy).order_by(DataRetentionPolicy.id.asc()))
        if row is None:
            row = DataRetentionPolicy(
                audit_log_retention_days=90,
                incident_archive_days=90,
                inactive_session_retention_days=30,
                revoked_token_cleanup_enabled=True,
            )
            db.add(row)
            db.commit()
            db.refresh(row)
        return row

    def update_retention_policy(
        self,
        db: Session,
        *,
        audit_log_retention_days: Optional[int] = None,
        incident_archive_days: Optional[int] = None,
        inactive_session_retention_days: Optional[int] = None,
        revoked_token_cleanup_enabled: Optional[bool] = None,
    ) -> DataRetentionPolicy:
        policy = self.get_or_create_retention_policy(db)
        if audit_log_retention_days is not None:
            policy.audit_log_retention_days = int(audit_log_retention_days)
        if incident_archive_days is not None:
            policy.incident_archive_days = int(incident_archive_days)
        if inactive_session_retention_days is not None:
            policy.inactive_session_retention_days = int(inactive_session_retention_days)
        if revoked_token_cleanup_enabled is not None:
            policy.revoked_token_cleanup_enabled = bool(revoked_token_cleanup_enabled)
        db.commit()
        db.refresh(policy)
        return policy

    def run_maintenance(
        self,
        db: Session,
        *,
        actor_username: str,
        actor_user_id: Optional[int] = None,
        archive_older_than_days: Optional[int] = None,
        audit_older_than_days: Optional[int] = None,
    ) -> Dict[str, int]:
        """Archive old resolved incidents, delete expired tokens, and prune aged logs safely."""
        policy = self.get_or_create_retention_policy(db)
        now = datetime.now(timezone.utc)

        archive_days = (
            archive_older_than_days
            if archive_older_than_days is not None
            else policy.incident_archive_days
        )
        archive_cutoff = now - timedelta(days=int(archive_days))

        to_archive = list(
            db.scalars(
                select(SafetyIncident)
                .where(SafetyIncident.status == "resolved")
                .where(SafetyIncident.resolved_at.is_not(None))
                .where(SafetyIncident.resolved_at <= archive_cutoff)
            ).all()
        )
        archived_count = 0
        for inc in to_archive:
            db.add(
                ArchivedIncident(
                    original_incident_id=inc.id,
                    profile_slug=inc.profile_slug,
                    incident_type=inc.incident_type,
                    severity=inc.severity,
                    status=inc.status,
                    summary=inc.summary,
                    resolution_notes=inc.resolution_notes,
                    original_created_at=inc.created_at,
                    archived_by=actor_username,
                )
            )
            # Clean up any evidence files on disk before cascading incident delete
            ev_items = list(
                db.scalars(
                    select(IncidentEvidence).where(IncidentEvidence.incident_id == inc.id)
                ).all()
            )
            for ev_item in ev_items:
                evidence_service.delete_evidence(db, ev_item.id)
            db.delete(inc)
            archived_count += 1

        purged_tokens = 0
        if policy.revoked_token_cleanup_enabled:
            res_tok = db.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))
            purged_tokens = int(res_tok.rowcount or 0)

        audit_days = (
            audit_older_than_days
            if audit_older_than_days is not None
            else policy.audit_log_retention_days
        )
        audit_cutoff = now - timedelta(days=int(audit_days))
        res_audit = db.execute(delete(AuditLog).where(AuditLog.created_at < audit_cutoff))
        purged_audit_logs = int(res_audit.rowcount or 0)

        db.commit()

        self.log_action(
            db,
            category="retention",
            action="database_maintenance_executed",
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            resource_type="database",
            details={
                "archived_incidents": archived_count,
                "purged_revoked_tokens": purged_tokens,
                "purged_audit_logs": purged_audit_logs,
            },
            commit=True,
        )

        return {
            "archived_incidents": archived_count,
            "purged_revoked_tokens": purged_tokens,
            "purged_audit_logs": purged_audit_logs,
        }

    def get_database_stats(self, db: Session) -> Dict[str, Any]:
        """Collect SQLite or PostgreSQL table row counts, mode, and active index metadata."""
        bind = db.get_bind()
        dialect_name = bind.dialect.name if bind is not None else "sqlite"
        active_indexes: List[str] = []
        journal_mode = dialect_name
        db_size_bytes: Optional[int] = None

        if dialect_name == "sqlite":
            index_rows = db.execute(
                text(
                    "SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ).fetchall()
            active_indexes = [r[0] for r in index_rows]
            journal_row = db.execute(text("PRAGMA journal_mode")).fetchone()
            journal_mode = str(journal_row[0]) if journal_row else "sqlite"
            db_url = str(db_session.engine.url)
            if db_url.startswith("sqlite:///"):
                raw_path = db_url.replace("sqlite:///", "", 1)
                p = Path(raw_path)
                if p.exists() and p.is_file():
                    db_size_bytes = p.stat().st_size
        elif dialect_name == "postgresql":
            index_rows = db.execute(
                text(
                    "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema() ORDER BY indexname"
                )
            ).fetchall()
            active_indexes = [r[0] for r in index_rows]
            journal_mode = "postgresql_mvcc"
            try:
                size_row = db.execute(text("SELECT pg_database_size(current_database())")).fetchone()
                if size_row and size_row[0] is not None:
                    db_size_bytes = int(size_row[0])
            except Exception:
                db_size_bytes = None

        return {
            "journal_mode": journal_mode,
            "database_size_bytes": db_size_bytes,
            "active_indexes": active_indexes,
            "table_counts": {
                "users": int(db.scalar(select(func.count(User.id))) or 0),
                "registered_cameras": int(db.scalar(select(func.count(RegisteredCamera.id))) or 0),
                "monitoring_sessions": int(db.scalar(select(func.count(MonitoringSession.id))) or 0),
                "detection_events": int(db.scalar(select(func.count(DetectionEvent.id))) or 0),
                "safety_incidents": int(db.scalar(select(func.count(SafetyIncident.id))) or 0),
                "archived_incidents": int(db.scalar(select(func.count(ArchivedIncident.id))) or 0),
                "alert_notifications": int(db.scalar(select(func.count(AlertNotification.id))) or 0),
                "audit_logs": int(db.scalar(select(func.count(AuditLog.id))) or 0),
            },
        }


audit_service = AuditService()
