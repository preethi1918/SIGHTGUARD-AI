"""Shared Pydantic v2 request and response schemas for SIGHTGUARD AI APIs."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Health and database readiness status."""

    status: str
    app_name: str
    version: str
    environment: str
    database_connected: bool
    active_profile_slug: Optional[str] = None
    timestamp: datetime


class SystemCapabilitiesResponse(BaseModel):
    """Explicit runtime capabilities, privacy guarantees, and model limitations."""

    app_name: str
    version: str
    local_processing_only: bool
    continuous_recording_enabled: bool
    external_upload_allowed: bool
    facial_recognition_enabled: bool = False
    biometric_identification_enabled: bool = False
    installed_packages: Dict[str, bool]
    limitations: List[str]
    available_profiles: List[Dict[str, Any]]


class ProfileOut(BaseModel):
    """Intelligence profile record returned by API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    tagline: str
    description: str
    is_active: bool
    config_json: Dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime


class ErrorResponse(BaseModel):
    """Standardized API error envelope."""

    detail: str
    error_code: str = "api_error"


class CameraDeviceOut(BaseModel):
    """Discoverable camera source metadata."""

    index: int
    name: str
    available: bool
    source_type: str


class CameraStartRequest(BaseModel):
    """Payload to start a monitoring session."""

    source: str = Field(default="browser_webcam", pattern="^(browser_webcam|opencv_webcam|synthetic_test)$")
    device_index: int = Field(default=0, ge=0, le=16)
    device_label: Optional[str] = Field(default=None, max_length=160)


class CameraStatusOut(BaseModel):
    """Live camera stream and active session telemetry."""

    running: bool
    source: str
    device_index: int
    device_label: str
    session_id: Optional[int] = None
    frames_processed: int = 0
    fps: float = 0.0
    is_test_mode: bool = False
    last_error: Optional[str] = None
    active_profile_slug: str


class AnalyzeFrameRequest(BaseModel):
    """Base64 frame payload for synchronous REST frame evaluation."""

    frame_jpeg: str = Field(..., min_length=10)
    include_frame_jpeg: bool = False


class VisionStatusOut(BaseModel):
    """Runtime status, thresholds, and latency telemetry of the shared CV engine."""

    backend: str
    model_loaded: bool
    status: str
    model_path: str
    confidence_threshold: float
    presence_threshold: float
    tracking_threshold: float
    num_poses: int
    inference_ms: float
    avg_inference_ms: float
    inference_fps: float
    frames_analyzed: int
    activity_model_source: str
    last_error: Optional[str] = None


class VisionConfigRequest(BaseModel):
    """Runtime threshold configuration payload for SharedVisionEngine."""

    confidence_threshold: Optional[float] = Field(default=None, ge=0.05, le=0.95)
    presence_threshold: Optional[float] = Field(default=None, ge=0.05, le=0.95)
    tracking_threshold: Optional[float] = Field(default=None, ge=0.05, le=0.95)
    num_poses: Optional[int] = Field(default=None, ge=1, le=10)


