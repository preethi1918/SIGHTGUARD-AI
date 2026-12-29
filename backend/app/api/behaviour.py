"""Behaviour analysis configuration and structured incident REST endpoints."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.schemas import (
    BehaviourConfigOut,
    BehaviourConfigUpdateRequest,
    BehaviourIncidentOut,
    IncidentAcknowledgeRequest,
)
from app.core.security import MANAGEMENT_ROLES, OPERATIONAL_ROLES, get_current_user, require_roles
from app.database.models import DetectionEvent, IncidentTimelineEntry, SafetyIncident, User
from app.database.session import get_db
from app.services.audit_service import audit_service
from app.vision.shared_engine import shared_vision_engine

router = APIRouter(prefix="/api/behaviour", tags=["Behaviour & Incidents"])


def _to_incident_out(inc: SafetyIncident, ev: Optional[DetectionEvent]) -> BehaviourIncidentOut:
    meta = ev.metadata_json if ev and isinstance(ev.metadata_json, dict) else {}
    return BehaviourIncidentOut(
        id=inc.id,
        session_id=inc.session_id,
        event_id=inc.event_id,
        profile_slug=inc.profile_slug,
        incident_type=inc.incident_type,
        risk_level=str(meta.get("risk_level") or inc.severity or "MEDIUM").upper(),
        status=inc.status,
        summary=inc.summary,
        requires_verification=inc.requires_verification,
        is_candidate=bool(meta.get("is_candidate", True)),
        confidence=float(ev.confidence) if ev else 0.0,
        camera_id=str(meta.get("camera_id") or "camera:0"),
        track_id=meta.get("track_id"),
        consecutive_frames=int(meta.get("consecutive_frames") or 1),
        acknowledged_by=inc.acknowledged_by,
        resolved_at=inc.resolved_at,
        created_at=inc.created_at,
    )


@router.get("/config", response_model=BehaviourConfigOut)
def get_behaviour_config(_user: User = Depends(get_current_user)) -> BehaviourConfigOut:
    """Return active temporal behaviour rules, polygon coordinates, and thresholds."""
    return BehaviourConfigOut(**shared_vision_engine.behaviour_engine.get_config())


@router.post("/config", response_model=BehaviourConfigOut)
def update_behaviour_config(
    payload: BehaviourConfigUpdateRequest,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> BehaviourConfigOut:
    """Update behaviour detection thresholds, polygon coordinates, and cooldown settings."""
    updates = payload.model_dump(exclude_none=True)
    if "restricted_zone_polygon" in updates:
        poly = updates["restricted_zone_polygon"]
        for pt in poly:
            if len(pt) != 2 or not (0.0 <= pt[0] <= 1.0 and 0.0 <= pt[1] <= 1.0):
                raise HTTPException(
                    status_code=422,
                    detail="Polygon vertices must be [x, y] normalized coordinates in [0.0, 1.0].",
                )
    updated = shared_vision_engine.behaviour_engine.update_config(updates)
    audit_service.log_action(
        db,
        category="config",
        action="behaviour_config_updated",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="behaviour_config",
        details=updates,
    )
    return BehaviourConfigOut(**updated)


@router.get("/incidents", response_model=List[BehaviourIncidentOut])
def list_behaviour_incidents(
    risk_level: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    incident_type: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[BehaviourIncidentOut]:
    """Query persisted behaviour incidents with optional risk, status, and type filters."""
    stmt = (
        select(SafetyIncident)
        .options(joinedload(SafetyIncident.event))
        .order_by(SafetyIncident.created_at.desc(), SafetyIncident.id.desc())
    )
    if status:
        stmt = stmt.where(SafetyIncident.status == status)
    if incident_type:
        stmt = stmt.where(SafetyIncident.incident_type == incident_type)
    rows = db.scalars(stmt.limit(limit)).unique().all()

    results: List[BehaviourIncidentOut] = []
    for inc in rows:
        out = _to_incident_out(inc, inc.event)
        if risk_level and out.risk_level.upper() != risk_level.upper():
            continue
        results.append(out)
    return results


@router.post("/incidents/{incident_id}/acknowledge", response_model=BehaviourIncidentOut)
def acknowledge_incident(
    incident_id: int,
    payload: IncidentAcknowledgeRequest,
    current_user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> BehaviourIncidentOut:
    """Acknowledge an open safety/behaviour incident."""
    inc = db.get(SafetyIncident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    actor = payload.acknowledged_by or current_user.username
    inc.status = "acknowledged"
    inc.acknowledged_by = actor
    db.add(
        IncidentTimelineEntry(
            incident_id=inc.id,
            action="acknowledged",
            actor=actor,
            note=f"Incident acknowledged by {actor}.",
        )
    )
    db.commit()
    db.refresh(inc)
    audit_service.log_action(
        db,
        category="incident",
        action="incident_acknowledged",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="incident",
        resource_id=str(inc.id),
        details={"acknowledged_by": actor, "incident_type": inc.incident_type},
    )
    ev = db.get(DetectionEvent, inc.event_id) if inc.event_id else None
    return _to_incident_out(inc, ev)


@router.post("/incidents/{incident_id}/resolve", response_model=BehaviourIncidentOut)
def resolve_incident(
    incident_id: int,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> BehaviourIncidentOut:
    """Mark a safety/behaviour incident as resolved."""
    inc = db.get(SafetyIncident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    inc.status = "resolved"
    inc.resolved_at = datetime.now(timezone.utc)
    db.add(
        IncidentTimelineEntry(
            incident_id=inc.id,
            action="resolved",
            actor=current_user.username,
            note=f"Incident marked as resolved by {current_user.username}.",
        )
    )
    db.commit()
    db.refresh(inc)
    audit_service.log_action(
        db,
        category="incident",
        action="incident_resolved",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="incident",
        resource_id=str(inc.id),
        details={"incident_type": inc.incident_type},
    )
    ev = db.get(DetectionEvent, inc.event_id) if inc.event_id else None
    return _to_incident_out(inc, ev)


@router.get("/events")
def list_recent_behaviour_events(
    limit: int = Query(default=25, ge=1, le=100),
    _user: User = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Return latest in-memory verified behaviour notifications."""
    return shared_vision_engine.behaviour_engine.get_recent_events(limit=limit)
