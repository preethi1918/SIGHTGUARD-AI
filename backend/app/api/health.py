"""Health, readiness, and system capabilities endpoints."""

from datetime import datetime, timezone
import importlib.util
from typing import Any, Dict

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.schemas import HealthResponse, ProfileOut, SystemCapabilitiesResponse
from app.core.config import get_settings
from app.database.models import IntelligenceProfile
from app.database.session import get_db
from app.vision.shared_engine import shared_vision_engine

router = APIRouter(prefix="/api", tags=["System"])


def _has_package(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Verify API availability and SQLite database connectivity."""
    settings = get_settings()
    db_ok = False
    active_slug = None
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
        active = db.scalar(select(IntelligenceProfile).where(IntelligenceProfile.is_active.is_(True)))
        active_slug = active.slug if active else None
    except Exception:
        db_ok = False

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database_connected=db_ok,
        active_profile_slug=active_slug,
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/health/ready")
def readiness_check(db: Session = Depends(get_db)) -> JSONResponse:
    """Production container readiness probe verifying DB connectivity and runtime state."""
    settings = get_settings()
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    vision_status = shared_vision_engine.get_status()
    db_dialect = db.get_bind().dialect.name if db.get_bind() is not None else "unknown"
    payload: Dict[str, Any] = {
        "ready": db_ok,
        "database_connected": db_ok,
        "database_dialect": db_dialect,
        "environment": settings.app_env,
        "vision_status": vision_status.get("status"),
        "model_loaded": bool(vision_status.get("model_loaded", False)),
        "ephemeral_filesystem": settings.is_ephemeral_filesystem,
        "local_processing_only": settings.privacy_local_processing_only,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


@router.get("/system/capabilities", response_model=SystemCapabilitiesResponse)
def system_capabilities(db: Session = Depends(get_db)) -> SystemCapabilitiesResponse:
    """Report runtime module availability, privacy guarantees, and limitations."""
    settings = get_settings()
    profiles = db.scalars(select(IntelligenceProfile).order_by(IntelligenceProfile.id)).all()
    limitations = [
        "Standard 2D laptop webcams cannot measure reliable physical distances.",
        "Fall-like movement detections are heuristic/temporal candidates requiring human verification, not confirmed medical emergencies.",
        "PPE checks without custom fine-tuned PPE weights use transparent pose-ROI color/region heuristics.",
        "Visual assistance scene descriptions reflect only detected objects and OCR text and must not replace certified mobility aids.",
        "Facial recognition and biometric identification are strictly disabled by design.",
    ]
    if settings.is_ephemeral_filesystem:
        limitations.append(
            "Cloud container disk is ephemeral: incident metadata and audit logs persist in PostgreSQL, while binary snapshot files are disabled until external object storage is configured."
        )

    return SystemCapabilitiesResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        local_processing_only=settings.privacy_local_processing_only,
        continuous_recording_enabled=settings.privacy_continuous_recording,
        external_upload_allowed=settings.privacy_external_upload_allowed,
        facial_recognition_enabled=False,
        biometric_identification_enabled=False,
        ephemeral_filesystem=settings.is_ephemeral_filesystem,
        evidence_snapshot_storage=(
            "disabled_ephemeral_disk" if settings.is_ephemeral_filesystem else "local_consent_gated"
        ),
        installed_packages={
            "opencv": _has_package("cv2"),
            "mediapipe": _has_package("mediapipe"),
            "onnxruntime": _has_package("onnxruntime"),
            "torch": _has_package("torch"),
            "torchvision": _has_package("torchvision"),
            "easyocr": _has_package("easyocr"),
            "scikit_learn": _has_package("sklearn"),
            "openai": _has_package("openai"),
        },
        limitations=limitations,
        available_profiles=[ProfileOut.model_validate(p).model_dump() for p in profiles],
    )
