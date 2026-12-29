"""Configurable AI safety monitoring profile API endpoints."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import SafetyProfileOut, SafetyProfileUpdateRequest
from app.core.security import MANAGEMENT_ROLES, get_current_user, require_roles
from app.database.models import User
from app.database.session import get_db
from app.services.audit_service import audit_service
from app.services.profile_service import profile_service

router = APIRouter(prefix="/api/profiles", tags=["Safety Profiles"])


@router.get("", response_model=List[SafetyProfileOut])
def list_safety_profiles(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[SafetyProfileOut]:
    """List all configurable safety monitoring profiles."""
    return [SafetyProfileOut.model_validate(p) for p in profile_service.list_profiles(db)]


@router.get("/active", response_model=SafetyProfileOut)
def get_active_safety_profile(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SafetyProfileOut:
    """Return the currently active safety monitoring profile."""
    active = profile_service.get_active(db)
    if active is None:
        raise HTTPException(status_code=404, detail="No active safety profile found.")
    return SafetyProfileOut.model_validate(active)


@router.post("/{slug}/select", response_model=SafetyProfileOut)
def select_safety_profile(
    slug: str,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> SafetyProfileOut:
    """Activate a safety monitoring profile and synchronize behaviour & alert engines."""
    selected = profile_service.select_profile(db, slug)
    if selected is None:
        raise HTTPException(status_code=404, detail=f"Safety profile '{slug}' not found.")
    audit_service.log_action(
        db,
        category="config",
        action="safety_profile_selected",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="safety_profile",
        resource_id=slug,
    )
    return SafetyProfileOut.model_validate(selected)


@router.put("/{slug}", response_model=SafetyProfileOut)
def update_safety_profile(
    slug: str,
    payload: SafetyProfileUpdateRequest,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> SafetyProfileOut:
    """Update profile-specific observable behaviour rules, thresholds, and alert rules."""
    try:
        updated = profile_service.update_profile(
            db,
            slug=slug,
            description=payload.description,
            rules_updates=payload.rules_json,
            alert_updates=payload.alert_rules_json,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=404, detail=f"Safety profile '{slug}' not found.")
    audit_service.log_action(
        db,
        category="config",
        action="safety_profile_updated",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="safety_profile",
        resource_id=slug,
        details={"updated_fields": list(payload.model_dump(exclude_none=True).keys())},
    )
    return SafetyProfileOut.model_validate(updated)
