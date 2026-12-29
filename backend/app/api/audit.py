"""Security audit log, database stats, retention policy, and archival API endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import (
    ArchivedIncidentOut,
    AuditLogOut,
    DatabaseStatsOut,
    DataRetentionPolicyOut,
    DataRetentionUpdateRequest,
    MaintenanceResultOut,
)
from app.core.security import ADMIN_ROLES, MANAGEMENT_ROLES, get_current_user, require_roles
from app.database.models import ArchivedIncident, User
from app.database.session import get_db
from app.services.audit_service import audit_service

router = APIRouter(prefix="/api/audit", tags=["Audit & Database"])


@router.get("/logs", response_model=List[AuditLogOut])
def list_audit_logs(
    category: Optional[str] = Query(default=None),
    actor: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> List[AuditLogOut]:
    """Query immutable user, incident, camera, and config audit logs."""
    rows = audit_service.list_logs(db, category=category, actor=actor, limit=limit)
    return [AuditLogOut.model_validate(r) for r in rows]


@router.get("/incidents/{incident_id}", response_model=List[AuditLogOut])
def get_incident_audit_history(
    incident_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AuditLogOut]:
    """Fetch audit entries scoped to a specific incident ID."""
    rows = audit_service.list_logs(
        db, resource_type="incident", resource_id=str(incident_id), limit=200
    )
    return [AuditLogOut.model_validate(r) for r in rows]


@router.get("/stats", response_model=DatabaseStatsOut)
def get_database_stats(
    _admin: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> DatabaseStatsOut:
    """Return SQLite WAL status, active query indexes, and table row counts."""
    return DatabaseStatsOut(**audit_service.get_database_stats(db))


@router.get("/retention", response_model=DataRetentionPolicyOut)
def get_data_retention_policy(
    _user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> DataRetentionPolicyOut:
    """Return configured retention windows for audit logs, archives, and revoked tokens."""
    return DataRetentionPolicyOut.model_validate(
        audit_service.get_or_create_retention_policy(db)
    )


@router.put("/retention", response_model=DataRetentionPolicyOut)
def update_data_retention_policy(
    payload: DataRetentionUpdateRequest,
    admin: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> DataRetentionPolicyOut:
    """Update retention policy settings and record configuration audit entry."""
    updated = audit_service.update_retention_policy(
        db,
        audit_log_retention_days=payload.audit_log_retention_days,
        incident_archive_days=payload.incident_archive_days,
        inactive_session_retention_days=payload.inactive_session_retention_days,
        revoked_token_cleanup_enabled=payload.revoked_token_cleanup_enabled,
    )
    audit_service.log_action(
        db,
        category="config",
        action="retention_policy_updated",
        actor_user_id=admin.id,
        actor_username=admin.username,
        resource_type="retention_policy",
        details=payload.model_dump(exclude_none=True),
    )
    return DataRetentionPolicyOut.model_validate(updated)


@router.post("/maintenance", response_model=MaintenanceResultOut)
def run_database_maintenance(
    archive_older_than_days: Optional[int] = Query(default=None, ge=0, le=3650),
    audit_older_than_days: Optional[int] = Query(default=None, ge=0, le=3650),
    admin: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> MaintenanceResultOut:
    """Execute safe archival of old resolved incidents and cleanup of expired tokens/logs."""
    res = audit_service.run_maintenance(
        db,
        actor_username=admin.username,
        actor_user_id=admin.id,
        archive_older_than_days=archive_older_than_days,
        audit_older_than_days=audit_older_than_days,
    )
    return MaintenanceResultOut(**res)


@router.get("/archives", response_model=List[ArchivedIncidentOut])
def list_archived_incidents(
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> List[ArchivedIncidentOut]:
    """List safely archived resolved incidents."""
    rows = db.scalars(
        select(ArchivedIncident)
        .order_by(ArchivedIncident.archived_at.desc(), ArchivedIncident.id.desc())
        .limit(limit)
    ).all()
    return [ArchivedIncidentOut.model_validate(r) for r in rows]
