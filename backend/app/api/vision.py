"""Shared computer vision status and runtime configuration endpoints."""

from fastapi import APIRouter

from app.api.schemas import VisionConfigRequest, VisionStatusOut
from app.vision.shared_engine import shared_vision_engine

router = APIRouter(prefix="/api/vision", tags=["Vision"])


@router.get("/status", response_model=VisionStatusOut)
def get_vision_status() -> VisionStatusOut:
    """Return MediaPipe PoseLandmarker status, thresholds, and latency metrics."""
    return VisionStatusOut(**shared_vision_engine.get_status())


@router.post("/config", response_model=VisionStatusOut)
def update_vision_config(payload: VisionConfigRequest) -> VisionStatusOut:
    """Update detection confidence thresholds and pose limits at runtime."""
    updated = shared_vision_engine.configure(
        confidence_threshold=payload.confidence_threshold,
        presence_threshold=payload.presence_threshold,
        tracking_threshold=payload.tracking_threshold,
        num_poses=payload.num_poses,
    )
    return VisionStatusOut(**updated)


@router.post("/reload", response_model=VisionStatusOut)
def reload_vision_model() -> VisionStatusOut:
    """Attempt to reload the configured MediaPipe PoseLandmarker model asset."""
    shared_vision_engine.pose_estimator.reload()
    return VisionStatusOut(**shared_vision_engine.get_status())
