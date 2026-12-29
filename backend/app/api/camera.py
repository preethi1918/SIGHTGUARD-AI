"""Camera device discovery, lifecycle control, and frame evaluation REST endpoints."""

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.schemas import (
    AnalyzeFrameRequest,
    CameraDeviceOut,
    CameraStartRequest,
    CameraStatusOut,
)
from app.core.security import OPERATIONAL_ROLES, get_current_user, require_roles
from app.database.models import User
from app.vision.camera import camera_manager, enumerate_opencv_devices
from app.vision.pipeline import decode_base64_frame

router = APIRouter(prefix="/api/camera", tags=["Camera"])


@router.get("/devices", response_model=List[CameraDeviceOut])
def list_camera_devices(_user: User = Depends(get_current_user)) -> List[CameraDeviceOut]:
    """List locally probed OpenCV cameras (browser cameras are enumerated client-side)."""
    devices = enumerate_opencv_devices(max_indices=3)
    return [
        CameraDeviceOut(
            index=d.index,
            name=d.name,
            available=d.available,
            source_type=d.source_type,
        )
        for d in devices
    ]


@router.get("/status", response_model=CameraStatusOut)
def get_camera_status(_user: User = Depends(get_current_user)) -> CameraStatusOut:
    """Return current streaming status, session info, and rolling FPS."""
    return CameraStatusOut(**camera_manager.get_status())


@router.post("/start", response_model=CameraStatusOut)
def start_camera(
    payload: CameraStartRequest,
    _user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
) -> CameraStatusOut:
    """Start monitoring session for browser webcam, OpenCV webcam, or synthetic test mode."""
    try:
        state = camera_manager.start(
            source=payload.source,  # type: ignore[arg-type]
            device_index=payload.device_index,
            device_label=payload.device_label,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return CameraStatusOut(**state)


@router.post("/stop", response_model=CameraStatusOut)
def stop_camera(_user: User = Depends(require_roles(*OPERATIONAL_ROLES))) -> CameraStatusOut:
    """Stop active camera stream and close the current monitoring session."""
    return CameraStatusOut(**camera_manager.stop())


@router.post("/analyze-frame")
def analyze_frame(
    payload: AnalyzeFrameRequest,
    _user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
) -> Dict[str, Any]:
    """Process a single base64-encoded frame in memory without persisting video."""
    frame = decode_base64_frame(payload.frame_jpeg)
    if frame is None:
        raise HTTPException(
            status_code=422,
            detail="Invalid or unreadable base64 image frame.",
        )
    return camera_manager.ingest_frame(
        frame,
        include_frame_jpeg=payload.include_frame_jpeg,
    )
