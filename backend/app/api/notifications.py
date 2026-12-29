"""Real-time safety alert notification history and routing settings endpoints."""

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.schemas import (
    AlertNotificationOut,
    IncidentAcknowledgeRequest,
    NotificationSettingOut,
    NotificationSettingUpdateRequest,
)
from app.core.security import MANAGEMENT_ROLES, OPERATIONAL_ROLES, get_current_user, require_roles
from app.database.models import User
from app.database.session import get_db
from app.services.audit_service import audit_service
from app.services.notification_service import notification_service

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


@router.get("", response_model=List[AlertNotificationOut])
def list_notifications(
    severity: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    camera_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AlertNotificationOut]:
    """List persisted real-time safety notifications."""
    rows = notification_service.list_notifications(
        db, severity=severity, status=status, camera_id=camera_id, limit=limit
    )
    return [AlertNotificationOut.model_validate(r) for r in rows]


@router.get("/unread-count")
def get_unread_count(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, int]:
    """Return count of unread alert notifications."""
    return {"unread_count": notification_service.unread_count(db)}


@router.post("/mark-read")
def mark_all_notifications_read(
    _user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> Dict[str, int]:
    """Mark all currently unread notifications as read."""
    updated = notification_service.mark_all_read(db)
    return {"updated": updated}


@router.post("/{notification_id}/acknowledge", response_model=AlertNotificationOut)
def acknowledge_notification(
    notification_id: int,
    payload: IncidentAcknowledgeRequest,
    current_user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> AlertNotificationOut:
    """Acknowledge a notification and sync its linked incident status."""
    actor = payload.acknowledged_by or current_user.username
    row = notification_service.acknowledge(db, notification_id, actor=actor)
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    return AlertNotificationOut.model_validate(row)


@router.post("/{notification_id}/resolve", response_model=AlertNotificationOut)
def resolve_notification(
    notification_id: int,
    _user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> AlertNotificationOut:
    """Resolve a notification and sync its linked incident status."""
    row = notification_service.resolve(db, notification_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    return AlertNotificationOut.model_validate(row)


@router.get("/settings", response_model=NotificationSettingOut)
def get_notification_settings(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationSettingOut:
    """Fetch notification preferences, sound setting, and per-camera routing rules."""
    return NotificationSettingOut.model_validate(notification_service.get_or_create_settings(db))


@router.put("/settings", response_model=NotificationSettingOut)
def update_notification_settings(
    payload: NotificationSettingUpdateRequest,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> NotificationSettingOut:
    """Update notification preferences, cooldown, muted cameras, and camera routing."""
    row = notification_service.update_settings(db, payload.model_dump(exclude_none=True))
    audit_service.log_action(
        db,
        category="config",
        action="notification_settings_updated",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="notification_settings",
        details=payload.model_dump(exclude_none=True),
    )
    return NotificationSettingOut.model_validate(row)
