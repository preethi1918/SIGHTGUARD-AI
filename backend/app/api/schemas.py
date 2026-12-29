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
