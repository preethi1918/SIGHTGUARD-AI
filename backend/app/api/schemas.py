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
    ephemeral_filesystem: bool = False
    evidence_snapshot_storage: str = "local_consent_gated"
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


class BehaviourConfigOut(BaseModel):
    """Active temporal behaviour analysis settings."""

    fall_detection_enabled: bool
    loitering_detection_enabled: bool
    restricted_zone_enabled: bool
    unusual_movement_enabled: bool
    restricted_zone_polygon: List[List[float]]
    loitering_duration_seconds: float
    min_consecutive_frames: int
    event_confidence_threshold: float
    fall_confidence_threshold: float
    cooldown_seconds: float
    unusual_speed_threshold: float


class BehaviourConfigUpdateRequest(BaseModel):
    """Partial runtime update for behaviour analysis rules and thresholds."""

    fall_detection_enabled: Optional[bool] = None
    loitering_detection_enabled: Optional[bool] = None
    restricted_zone_enabled: Optional[bool] = None
    unusual_movement_enabled: Optional[bool] = None
    restricted_zone_polygon: Optional[List[List[float]]] = Field(default=None, min_length=3)
    loitering_duration_seconds: Optional[float] = Field(default=None, ge=0.5, le=3600.0)
    min_consecutive_frames: Optional[int] = Field(default=None, ge=1, le=30)
    event_confidence_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.99)
    fall_confidence_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.99)
    cooldown_seconds: Optional[float] = Field(default=None, ge=0.5, le=600.0)
    unusual_speed_threshold: Optional[float] = Field(default=None, ge=0.1, le=5.0)


class BehaviourIncidentOut(BaseModel):
    """Structured safety/behaviour incident response."""

    id: int
    session_id: Optional[int] = None
    event_id: Optional[int] = None
    profile_slug: str
    incident_type: str
    risk_level: str
    status: str
    summary: str
    requires_verification: bool
    is_candidate: bool = True
    confidence: float = 0.0
    camera_id: str = "unknown"
    track_id: Optional[int] = None
    consecutive_frames: int = 1
    acknowledged_by: Optional[str] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime


class IncidentAcknowledgeRequest(BaseModel):
    """Payload to acknowledge an incident."""

    acknowledged_by: str = Field(default="local_operator", min_length=1, max_length=64)


class NotificationSettingOut(BaseModel):
    """Alert routing, sound, browser push, and cooldown settings."""

    model_config = ConfigDict(from_attributes=True)

    enabled: bool
    browser_notifications_enabled: bool
    sound_enabled: bool
    min_severity: str
    cooldown_seconds: float
    muted_cameras_json: List[str] = Field(default_factory=list)
    camera_routes_json: Dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime


class NotificationSettingUpdateRequest(BaseModel):
    """Partial update payload for alert notification settings."""

    enabled: Optional[bool] = None
    browser_notifications_enabled: Optional[bool] = None
    sound_enabled: Optional[bool] = None
    min_severity: Optional[str] = Field(default=None, pattern="^(LOW|MEDIUM|HIGH|low|medium|high)$")
    cooldown_seconds: Optional[float] = Field(default=None, ge=0.0, le=3600.0)
    muted_cameras_json: Optional[List[str]] = None
    camera_routes_json: Optional[Dict[str, Any]] = None


class AlertNotificationOut(BaseModel):
    """Alert notification item returned by API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_id: Optional[int] = None
    session_id: Optional[int] = None
    camera_id: str
    event_type: str
    severity: str
    title: str
    message: str
    confidence: float
    channels_json: List[str] = Field(default_factory=list)
    status: str
    acknowledged_by: Optional[str] = None
    acknowledged_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime


class IncidentTimelineEntryOut(BaseModel):
    """Chronological timeline entry on an incident."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_id: int
    action: str
    actor: str
    note: str
    created_at: datetime


class IncidentEvidenceOut(BaseModel):
    """Metadata for a consent-gated snapshot attached to an incident."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_id: int
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    purpose: str
    created_at: datetime


class IncidentDetailOut(BehaviourIncidentOut):
    """Full incident detail including resolution notes, timeline, and evidence."""

    resolution_notes: Optional[str] = None
    timeline: List[IncidentTimelineEntryOut] = Field(default_factory=list)
    evidence_items: List[IncidentEvidenceOut] = Field(default_factory=list)


class IncidentResolveRequest(BaseModel):
    """Optional resolution notes when updating or resolving an incident."""

    resolution_notes: str = Field(..., min_length=1, max_length=2000)
    actor: str = Field(default="local_operator", min_length=1, max_length=64)


class EvidencePolicyOut(BaseModel):
    """Configurable snapshot capture and evidence retention settings."""

    model_config = ConfigDict(from_attributes=True)

    snapshot_capture_enabled: bool
    retention_days: int
    auto_purge_enabled: bool
    updated_at: datetime


class EvidencePolicyUpdateRequest(BaseModel):
    """Update payload for retention days and consent-gated snapshot capture."""

    snapshot_capture_enabled: Optional[bool] = None
    retention_days: Optional[int] = Field(default=None, ge=1, le=3650)
    auto_purge_enabled: Optional[bool] = None


class ConsentRecordOut(BaseModel):
    """Purpose-specific user consent status."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    purpose: str
    granted: bool
    scope_description: str
    granted_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    updated_at: datetime


class ConsentUpdateRequest(BaseModel):
    """Explicit consent grant or revocation request."""

    granted: bool


class CameraRegisterRequest(BaseModel):
    """Payload to register a new camera feed in the multi-camera registry."""

    camera_id: str = Field(..., min_length=2, max_length=80, pattern="^[a-zA-Z0-9_-]+$")
    name: str = Field(..., min_length=1, max_length=120)
    location: str = Field(default="General Area", max_length=160)
    source_type: str = Field(
        default="browser_webcam", pattern="^(browser_webcam|opencv_webcam|synthetic_test)$"
    )
    device_index: int = Field(default=0, ge=0, le=16)
    browser_device_id: Optional[str] = Field(default=None, max_length=200)
    enabled: bool = True


class CameraUpdateRequest(BaseModel):
    """Partial update payload for camera configuration."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    location: Optional[str] = Field(default=None, max_length=160)
    source_type: Optional[str] = Field(
        default=None, pattern="^(browser_webcam|opencv_webcam|synthetic_test)$"
    )
    device_index: Optional[int] = Field(default=None, ge=0, le=16)
    browser_device_id: Optional[str] = Field(default=None, max_length=200)
    enabled: Optional[bool] = None


class RegisteredCameraOut(BaseModel):
    """Registered camera metadata merged with live stream health."""

    id: int
    camera_id: str
    name: str
    location: str
    source_type: str
    device_index: int
    browser_device_id: Optional[str] = None
    enabled: bool
    status: str
    running: bool
    session_id: Optional[int] = None
    frames_processed: int
    fps: float
    uptime_seconds: float
    is_test_mode: bool
    last_error: Optional[str] = None
    open_incidents: int = 0
    total_incidents: int = 0
    created_at: datetime
    updated_at: datetime


class CameraFleetHealthOut(BaseModel):
    """Fleet health metrics and documented platform camera limitations."""

    total_cameras: int
    active_cameras: int
    degraded_cameras: int
    disabled_cameras: int
    cameras: List[RegisteredCameraOut]
    platform_notes: List[str]


class SafetyProfileOut(BaseModel):
    """Configurable AI safety monitoring profile."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    description: str
    is_active: bool
    rules_json: Dict[str, Any] = Field(default_factory=dict)
    alert_rules_json: Dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime


class SafetyProfileUpdateRequest(BaseModel):
    """Update observable safety behaviour and alert rules for a safety profile."""

    model_config = ConfigDict(extra="forbid")

    description: Optional[str] = Field(default=None, max_length=1000)
    rules_json: Optional[Dict[str, Any]] = None
    alert_rules_json: Optional[Dict[str, Any]] = None


class AnalyticsOverviewOut(BaseModel):
    """Database-grounded safety analytics and system performance summary."""

    start_date: Optional[str] = None
    end_date: Optional[str] = None
    total_incidents: int
    resolved_incidents: int
    pending_incidents: int
    acknowledged_incidents: int
    risk_distribution: List[Dict[str, Any]]
    trends_by_date: List[Dict[str, Any]]
    camera_analytics: List[Dict[str, Any]]
    event_type_distribution: List[Dict[str, Any]]
    monitoring_uptime_seconds: float
    total_sessions: int
    active_sessions: int
    total_frames_processed: int
    avg_stream_fps: float
    performance_metrics: Dict[str, Any]


class UserOut(BaseModel):
    """Authenticated user public metadata (never exposes password hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str
    role: str
    is_active: bool
    created_at: datetime


class AuthRegisterRequest(BaseModel):
    """User registration request payload."""

    username: str = Field(..., min_length=3, max_length=64, pattern="^[a-zA-Z0-9_.-]+$")
    display_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role: Optional[str] = Field(
        default=None,
        pattern="^(administrator|security_manager|monitoring_operator|viewer)$",
    )


class AuthLoginRequest(BaseModel):
    """User login request payload."""

    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    """JWT access token response envelope."""

    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserOut


class UserRoleUpdateRequest(BaseModel):
    """Admin payload updating a user's RBAC role."""

    role: str = Field(
        ..., pattern="^(administrator|security_manager|monitoring_operator|viewer)$"
    )


class UserStatusUpdateRequest(BaseModel):
    """Admin payload activating or disabling a user account."""

    is_active: bool


class AuditLogOut(BaseModel):
    """Immutable audit log record response schema."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    category: str
    action: str
    actor_user_id: Optional[int] = None
    actor_username: str
    resource_type: str
    resource_id: Optional[str] = None
    details_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class DataRetentionPolicyOut(BaseModel):
    """Configurable retention windows for audit logs, archived incidents, and tokens."""

    model_config = ConfigDict(from_attributes=True)

    audit_log_retention_days: int
    incident_archive_days: int
    inactive_session_retention_days: int
    revoked_token_cleanup_enabled: bool
    updated_at: datetime


class DataRetentionUpdateRequest(BaseModel):
    """Update request for database retention rules."""

    audit_log_retention_days: Optional[int] = Field(default=None, ge=7, le=3650)
    incident_archive_days: Optional[int] = Field(default=None, ge=1, le=3650)
    inactive_session_retention_days: Optional[int] = Field(default=None, ge=1, le=3650)
    revoked_token_cleanup_enabled: Optional[bool] = None


class ArchivedIncidentOut(BaseModel):
    """Safely archived resolved incident record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    original_incident_id: int
    profile_slug: str
    incident_type: str
    severity: str
    status: str
    summary: str
    resolution_notes: Optional[str] = None
    original_created_at: datetime
    archived_at: datetime
    archived_by: str


class DatabaseStatsOut(BaseModel):
    """SQLite database size, WAL journal mode, indexes, and row-count telemetry."""

    journal_mode: str
    database_size_bytes: Optional[int] = None
    active_indexes: List[str] = Field(default_factory=list)
    table_counts: Dict[str, int] = Field(default_factory=dict)


class MaintenanceResultOut(BaseModel):
    """Summary counts from safe archival and retention cleanup execution."""

    archived_incidents: int
    purged_revoked_tokens: int
    purged_audit_logs: int


class VisionPerformanceOut(BaseModel):
    """Measured inference latency, resource telemetry, and scheduler settings."""

    sample_every_n_frames: int
    max_processing_width: int
    max_processing_height: int
    min_inference_interval_ms: float
    max_inflight_frames: int
    consecutive_error_recovery_threshold: int
    inflight_frames: int
    frames_total: int
    frames_analyzed: int
    frames_skipped_sampling: int
    frames_skipped_backpressure: int
    inference_errors: int
    recovery_attempts: int
    last_inference_ms: float
    avg_inference_ms: float
    p95_inference_ms: float
    cpu_percent: float
    memory_rss_mb: float
    per_camera: Dict[str, Any] = Field(default_factory=dict)


class VisionPerformanceUpdateRequest(BaseModel):
    """Update runtime inference sampling, resolution, and backpressure parameters."""

    sample_every_n_frames: Optional[int] = Field(default=None, ge=1, le=30)
    max_processing_width: Optional[int] = Field(default=None, ge=160, le=1920)
    max_processing_height: Optional[int] = Field(default=None, ge=120, le=1080)
    min_inference_interval_ms: Optional[float] = Field(default=None, ge=0.0, le=5000.0)
    max_inflight_frames: Optional[int] = Field(default=None, ge=1, le=32)
    consecutive_error_recovery_threshold: Optional[int] = Field(default=None, ge=1, le=20)











