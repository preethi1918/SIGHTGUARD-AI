"""Shared computer vision status and runtime configuration endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.schemas import (
    VisionConfigRequest,
    VisionPerformanceOut,
    VisionPerformanceUpdateRequest,
    VisionStatusOut,
)
from app.core.security import MANAGEMENT_ROLES, get_current_user, require_roles
from app.database.models import User
from app.database.session import get_db
from app.services.audit_service import audit_service
from app.vision.performance import performance_monitor
from app.vision.shared_engine import shared_vision_engine

router = APIRouter(prefix="/api/vision", tags=["Vision"])


@router.get("/status", response_model=VisionStatusOut)
def get_vision_status(_user: User = Depends(get_current_user)) -> VisionStatusOut:
    """Return MediaPipe PoseLandmarker status, thresholds, and latency metrics."""
    return VisionStatusOut(**shared_vision_engine.get_status())


@router.post("/config", response_model=VisionStatusOut)
def update_vision_config(
    payload: VisionConfigRequest,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> VisionStatusOut:
    """Update detection confidence thresholds and pose limits at runtime."""
    updated = shared_vision_engine.configure(
        confidence_threshold=payload.confidence_threshold,
        presence_threshold=payload.presence_threshold,
        tracking_threshold=payload.tracking_threshold,
        num_poses=payload.num_poses,
    )
    audit_service.log_action(
        db,
        category="config",
        action="vision_config_updated",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="vision_config",
        details=payload.model_dump(exclude_none=True),
    )
    return VisionStatusOut(**updated)


@router.post("/reload", response_model=VisionStatusOut)
def reload_vision_model(_user: User = Depends(require_roles(*MANAGEMENT_ROLES))) -> VisionStatusOut:
    """Attempt to reload the configured MediaPipe PoseLandmarker model asset."""
    shared_vision_engine.pose_estimator.reload()
    return VisionStatusOut(**shared_vision_engine.get_status())


@router.get("/performance", response_model=VisionPerformanceOut)
def get_vision_performance(_user: User = Depends(get_current_user)) -> VisionPerformanceOut:
    """Return frame sampling, backpressure, latency, CPU, memory, and per-camera resource stats."""
    return VisionPerformanceOut(**performance_monitor.get_metrics())


@router.put("/performance", response_model=VisionPerformanceOut)
def update_vision_performance(
    payload: VisionPerformanceUpdateRequest,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> VisionPerformanceOut:
    """Update frame sampling rate, inference resolution, and backpressure limits."""
    metrics = performance_monitor.configure(
        sample_every_n_frames=payload.sample_every_n_frames,
        max_processing_width=payload.max_processing_width,
        max_processing_height=payload.max_processing_height,
        min_inference_interval_ms=payload.min_inference_interval_ms,
        max_inflight_frames=payload.max_inflight_frames,
        consecutive_error_recovery_threshold=payload.consecutive_error_recovery_threshold,
    )
    audit_service.log_action(
        db,
        category="config",
        action="vision_performance_updated",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="vision_performance",
        details=payload.model_dump(exclude_none=True),
    )
    return VisionPerformanceOut(**metrics)
