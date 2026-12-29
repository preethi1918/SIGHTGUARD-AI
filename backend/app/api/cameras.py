"""Multi-camera registration, configuration, lifecycle, health, and incident endpoints."""

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.behaviour import _to_incident_out
from app.api.schemas import (
    BehaviourIncidentOut,
    CameraFleetHealthOut,
    CameraRegisterRequest,
    CameraUpdateRequest,
    RegisteredCameraOut,
)
from app.core.security import ADMIN_ROLES, OPERATIONAL_ROLES, get_current_user, require_roles
from app.database.models import DetectionEvent, RegisteredCamera, SafetyIncident, User
from app.database.session import get_db
from app.services.audit_service import audit_service
from app.vision.multi_camera import multi_camera_manager

router = APIRouter(prefix="/api/cameras", tags=["Multi-Camera"])


def _get_camera_or_404(db: Session, camera_id: str) -> RegisteredCamera:
    cam = db.scalar(select(RegisteredCamera).where(RegisteredCamera.camera_id == camera_id))
    if cam is None:
        raise HTTPException(status_code=404, detail=f"Camera '{camera_id}' not found.")
    return cam


@router.get("", response_model=List[RegisteredCameraOut])
def list_cameras(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[RegisteredCameraOut]:
    """List all registered cameras merged with live stream health and incident counts."""
    return [RegisteredCameraOut(**item) for item in multi_camera_manager.list_cameras_with_health(db)]


@router.get("/health", response_model=CameraFleetHealthOut)
def get_camera_fleet_health(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CameraFleetHealthOut:
    """Return multi-camera health summary and documented server-webcam limitations."""
    cams = [RegisteredCameraOut(**item) for item in multi_camera_manager.list_cameras_with_health(db)]
    return CameraFleetHealthOut(
        total_cameras=len(cams),
        active_cameras=sum(1 for c in cams if c.running),
        degraded_cameras=sum(1 for c in cams if c.status == "degraded"),
        disabled_cameras=sum(1 for c in cams if not c.enabled),
        cameras=cams,
        platform_notes=[
            "Browser webcams (getUserMedia) capture directly from client devices over HTTPS/localhost.",
            "Server-side OpenCV cameras require USB/integrated cameras attached directly to the backend host OS.",
            "On headless Linux/Windows servers without physical cameras, use Diagnostic Test Mode or browser webcams.",
        ],
    )


@router.post("", response_model=RegisteredCameraOut, status_code=201)
def register_camera(
    payload: CameraRegisterRequest,
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> RegisteredCameraOut:
    """Register a new camera source for grid monitoring."""
    existing = db.scalar(
        select(RegisteredCamera).where(RegisteredCamera.camera_id == payload.camera_id)
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Camera '{payload.camera_id}' already exists.")

    cam = RegisteredCamera(
        camera_id=payload.camera_id,
        name=payload.name,
        location=payload.location,
        source_type=payload.source_type,
        device_index=payload.device_index,
        browser_device_id=payload.browser_device_id,
        enabled=payload.enabled,
        status="idle" if payload.enabled else "disabled",
    )
    db.add(cam)
    db.commit()
    audit_service.log_action(
        db,
        category="camera",
        action="camera_registered",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="camera",
        resource_id=payload.camera_id,
        details={"source_type": payload.source_type, "location": payload.location},
    )
    items = multi_camera_manager.list_cameras_with_health(db)
    match = next(i for i in items if i["camera_id"] == payload.camera_id)
    return RegisteredCameraOut(**match)


@router.patch("/{camera_id}", response_model=RegisteredCameraOut)
def update_camera(
    camera_id: str,
    payload: CameraUpdateRequest,
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> RegisteredCameraOut:
    """Update camera configuration; disabling automatically stops active streams."""
    cam = _get_camera_or_404(db, camera_id)
    updates = payload.model_dump(exclude_none=True)
    for k, v in updates.items():
        setattr(cam, k, v)
    if updates.get("enabled") is False:
        multi_camera_manager.stop_camera(camera_id, final_status="disabled")
        cam.status = "disabled"
    elif updates.get("enabled") is True and cam.status == "disabled":
        cam.status = "idle"
    db.commit()
    audit_service.log_action(
        db,
        category="camera",
        action="camera_updated",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="camera",
        resource_id=camera_id,
        details=updates,
    )
    items = multi_camera_manager.list_cameras_with_health(db)
    match = next(i for i in items if i["camera_id"] == camera_id)
    return RegisteredCameraOut(**match)


@router.delete("/{camera_id}")
def delete_camera(
    camera_id: str,
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> Dict[str, bool]:
    """Stop active camera stream and remove camera from registry."""
    cam = _get_camera_or_404(db, camera_id)
    multi_camera_manager.stop_camera(camera_id)
    db.delete(cam)
    db.commit()
    audit_service.log_action(
        db,
        category="camera",
        action="camera_deleted",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="camera",
        resource_id=camera_id,
    )
    return {"deleted": True}


@router.post("/{camera_id}/enable", response_model=RegisteredCameraOut)
def enable_camera(
    camera_id: str,
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> RegisteredCameraOut:
    cam = _get_camera_or_404(db, camera_id)
    cam.enabled = True
    if cam.status == "disabled":
        cam.status = "idle"
    db.commit()
    audit_service.log_action(
        db,
        category="camera",
        action="camera_enabled",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="camera",
        resource_id=camera_id,
    )
    items = multi_camera_manager.list_cameras_with_health(db)
    match = next(i for i in items if i["camera_id"] == camera_id)
    return RegisteredCameraOut(**match)


@router.post("/{camera_id}/disable", response_model=RegisteredCameraOut)
def disable_camera(
    camera_id: str,
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> RegisteredCameraOut:
    cam = _get_camera_or_404(db, camera_id)
    multi_camera_manager.stop_camera(camera_id, final_status="disabled")
    cam.enabled = False
    cam.status = "disabled"
    db.commit()
    audit_service.log_action(
        db,
        category="camera",
        action="camera_disabled",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="camera",
        resource_id=camera_id,
    )
    items = multi_camera_manager.list_cameras_with_health(db)
    match = next(i for i in items if i["camera_id"] == camera_id)
    return RegisteredCameraOut(**match)


@router.post("/{camera_id}/start", response_model=RegisteredCameraOut)
def start_registered_camera(
    camera_id: str,
    source_override: Optional[str] = Query(default=None),
    current_user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> RegisteredCameraOut:
    """Start isolated monitoring session for a specific registered camera."""
    _get_camera_or_404(db, camera_id)
    try:
        multi_camera_manager.start_camera(camera_id, source_override=source_override)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    audit_service.log_action(
        db,
        category="camera",
        action="camera_started",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="camera",
        resource_id=camera_id,
        details={"source_override": source_override} if source_override else {},
    )
    items = multi_camera_manager.list_cameras_with_health(db)
    match = next(i for i in items if i["camera_id"] == camera_id)
    return RegisteredCameraOut(**match)


@router.post("/{camera_id}/stop", response_model=RegisteredCameraOut)
def stop_registered_camera(
    camera_id: str,
    current_user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> RegisteredCameraOut:
    """Stop isolated monitoring session for a specific registered camera."""
    _get_camera_or_404(db, camera_id)
    multi_camera_manager.stop_camera(camera_id)
    audit_service.log_action(
        db,
        category="camera",
        action="camera_stopped",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="camera",
        resource_id=camera_id,
    )
    items = multi_camera_manager.list_cameras_with_health(db)
    match = next(i for i in items if i["camera_id"] == camera_id)
    return RegisteredCameraOut(**match)


@router.get("/{camera_id}/incidents", response_model=List[BehaviourIncidentOut])
def get_camera_incidents(
    camera_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[BehaviourIncidentOut]:
    """List behaviour/safety incidents originating from a specific camera."""
    _get_camera_or_404(db, camera_id)
    rows = db.scalars(
        select(SafetyIncident)
        .join(DetectionEvent, SafetyIncident.event_id == DetectionEvent.id)
        .where(DetectionEvent.dedup_key.like(f"%:{camera_id}"))
        .order_by(SafetyIncident.created_at.desc(), SafetyIncident.id.desc())
        .limit(limit)
    ).all()
    results = []
    for inc in rows:
        ev = db.get(DetectionEvent, inc.event_id) if inc.event_id else None
        results.append(_to_incident_out(inc, ev))
    return results
