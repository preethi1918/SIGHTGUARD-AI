"""Relational SQLAlchemy ORM models for SIGHTGUARD AI."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class SchemaMigration(Base):
    """Tracks applied database schema migrations."""

    __tablename__ = "schema_migrations"

    version: Mapped[str] = mapped_column(String(64), primary_key=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class User(Base):
    """Local operator account/profile (no biometric or facial recognition data)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    role: Mapped[str] = mapped_column(String(32), default="viewer", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class RevokedToken(Base):
    """Tracks logged-out or revoked JWT token IDs (jti) until expiration."""

    __tablename__ = "revoked_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class IntelligenceProfile(Base):
    """Selectable intelligence profile backed by shared CV engine."""

    __tablename__ = "intelligence_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    tagline: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    sessions: Mapped[list["MonitoringSession"]] = relationship(back_populates="profile")
    events: Mapped[list["DetectionEvent"]] = relationship(back_populates="profile")
    incidents: Mapped[list["SafetyIncident"]] = relationship(back_populates="profile")


class MonitoringSession(Base):
    """Represents a webcam or test-mode monitoring run."""

    __tablename__ = "monitoring_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_slug: Mapped[str] = mapped_column(
        String(64), ForeignKey("intelligence_profiles.slug"), nullable=False, index=True
    )
    user_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    camera_source: Mapped[str] = mapped_column(String(32), default="opencv_webcam", nullable=False)
    camera_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    device_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    device_label: Mapped[str] = mapped_column(String(160), default="Default Webcam", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    frames_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_fps: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    profile: Mapped["IntelligenceProfile"] = relationship(back_populates="sessions")
    events: Mapped[list["DetectionEvent"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    activities: Mapped[list["ActivityRecord"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    incidents: Mapped[list["SafetyIncident"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class DetectionEvent(Base):
    """Persisted vision and profile intelligence event."""

    __tablename__ = "detection_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("monitoring_sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    profile_slug: Mapped[str] = mapped_column(
        String(64), ForeignKey("intelligence_profiles.slug"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(24), default="info", nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    person_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    objects_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    ocr_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    dedup_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    session: Mapped[Optional["MonitoringSession"]] = relationship(back_populates="events")
    profile: Mapped["IntelligenceProfile"] = relationship(back_populates="events")
    incident: Mapped[Optional["SafetyIncident"]] = relationship(back_populates="event", uselist=False)


class ActivityRecord(Base):
    """Human activity recognition record per tracked subject."""

    __tablename__ = "activity_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("monitoring_sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    track_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True)
    activity_label: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_anomalous: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    anomaly_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_fall_candidate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    model_source: Mapped[str] = mapped_column(String(48), default="kinematic_heuristic", nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    session: Mapped[Optional["MonitoringSession"]] = relationship(back_populates="activities")


class SafetyIncident(Base):
    """Safety, restricted-zone, or fall-like candidate incident requiring review."""

    __tablename__ = "safety_incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("monitoring_sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    event_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("detection_events.id", ondelete="SET NULL"), nullable=True
    )
    profile_slug: Mapped[str] = mapped_column(
        String(64), ForeignKey("intelligence_profiles.slug"), nullable=False, index=True
    )
    incident_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(24), default="medium", nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), default="open", nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    requires_verification: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    acknowledged_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    session: Mapped[Optional["MonitoringSession"]] = relationship(back_populates="incidents")
    event: Mapped[Optional["DetectionEvent"]] = relationship(back_populates="incident")
    profile: Mapped["IntelligenceProfile"] = relationship(back_populates="incidents")
    evidence_items: Mapped[list["IncidentEvidence"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    timeline_entries: Mapped[list["IncidentTimelineEntry"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )


class AnalyticsSnapshot(Base):
    """Periodic aggregated analytics bucket derived from real session telemetry."""

    __tablename__ = "analytics_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("monitoring_sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    profile_slug: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    bucket_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    people_count_avg: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    events_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    incidents_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    top_objects_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    activity_breakdown_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ChatMessage(Base):
    """Grounded AI assistant conversation history."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(String(64), default="default", nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    profile_slug: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    grounding_summary_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    provider_used: Mapped[str] = mapped_column(String(48), default="local_grounded", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class ConsentRecord(Base):
    """Purpose-specific user consent ledger for privacy-preserving controls."""

    __tablename__ = "consent_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    purpose: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    granted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    scope_description: Mapped[str] = mapped_column(Text, nullable=False)
    granted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    evidence_items: Mapped[list["IncidentEvidence"]] = relationship(back_populates="consent")


class IncidentEvidence(Base):
    """Optional snapshot metadata captured ONLY when explicit consent is active."""

    __tablename__ = "incident_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("safety_incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    consent_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("consent_records.id", ondelete="SET NULL"), nullable=True
    )
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(64), default="image/jpeg", nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(String(64), default="incident_snapshots", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    incident: Mapped["SafetyIncident"] = relationship(back_populates="evidence_items")
    consent: Mapped[Optional["ConsentRecord"]] = relationship(back_populates="evidence_items")


class NotificationSetting(Base):
    """Persisted alert routing, sound, browser permission, and cooldown preferences."""

    __tablename__ = "notification_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    browser_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sound_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    min_severity: Mapped[str] = mapped_column(String(16), default="LOW", nullable=False)
    cooldown_seconds: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    muted_cameras_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    camera_routes_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class AlertNotification(Base):
    """Real-time safety alert generated exclusively from verified behaviour events."""

    __tablename__ = "alert_notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("safety_incidents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    session_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("monitoring_sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    camera_id: Mapped[str] = mapped_column(String(80), default="browser_webcam:0", nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), default="MEDIUM", nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    channels_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    dedup_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(24), default="unread", nullable=False, index=True)
    acknowledged_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class IncidentTimelineEntry(Base):
    """Chronological lifecycle entry for an incident."""

    __tablename__ = "incident_timeline"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("safety_incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(48), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), default="system", nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    incident: Mapped["SafetyIncident"] = relationship(back_populates="timeline_entries")


class EvidencePolicy(Base):
    """Configurable retention and consent-gated snapshot capture settings."""

    __tablename__ = "evidence_policies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_capture_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    retention_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    auto_purge_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class RegisteredCamera(Base):
    """Registered camera source for multi-camera monitoring and health tracking."""

    __tablename__ = "registered_cameras"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camera_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    location: Mapped[str] = mapped_column(String(160), default="General Area", nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="browser_webcam", nullable=False)
    device_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    browser_device_id: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="idle", nullable=False)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class SafetyProfile(Base):
    """Configurable safety monitoring profile governing observable behaviours only."""

    __tablename__ = "safety_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rules_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    alert_rules_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class AuditLog(Base):
    """Immutable security, operational, incident, and configuration audit record."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_cat_created", "category", "created_at"),
        Index("ix_audit_logs_resource", "resource_type", "resource_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    actor_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_username: Mapped[str] = mapped_column(String(64), default="system", nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class DataRetentionPolicy(Base):
    """Configurable retention windows for audit logs, archived incidents, and tokens."""

    __tablename__ = "data_retention_policies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_log_retention_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    incident_archive_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    inactive_session_retention_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    revoked_token_cleanup_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ArchivedIncident(Base):
    """Safely archived resolved incident snapshot preserving resolution audit trail."""

    __tablename__ = "archived_incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    original_incident_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    profile_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    incident_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    original_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    archived_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    archived_by: Mapped[str] = mapped_column(String(64), nullable=False)
