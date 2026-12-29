"""Database initialization, schema migrations, and default seed data."""

import logging

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
import app.database.session as db_session
from app.database.models import (
    ConsentRecord,
    DataRetentionPolicy,
    EvidencePolicy,
    IntelligenceProfile,
    NotificationSetting,
    RegisteredCamera,
    SafetyProfile,
    SchemaMigration,
    User,
)
from app.database.session import Base

logger = logging.getLogger(__name__)

DEFAULT_PROFILES = [
    {
        "slug": "workplace_safety",
        "name": "Smart Workplace & Laboratory Safety",
        "tagline": "PPE checks, restricted zones, and fall-like candidate alerts",
        "description": (
            "Monitors workplace or laboratory scenes for personal protective equipment (helmet & "
            "safety vest estimation or custom PPE model), restricted-zone entry, and sudden "
            "fall-like movement candidates requiring human verification."
        ),
        "is_active": True,
        "config_json": {
            "modules": {
                "object_detection": True,
                "pose_estimation": True,
                "tracking": True,
                "activity_recognition": True,
                "ocr": False,
                "ppe_check": True,
            },
            "restricted_zone": {"enabled": True, "x1": 0.62, "y1": 0.15, "x2": 0.96, "y2": 0.92},
            "require_helmet": True,
            "require_vest": True,
            "fall_candidate_alert": True,
            "cooldown_seconds": 8.0,
        },
    },
    {
        "slug": "visual_assistance",
        "name": "AI Assistant for Visually Impaired People",
        "tagline": "Real-time object naming, OCR text reading, and voice guidance",
        "description": (
            "Provides real-time object recognition, scene summaries grounded strictly in visible "
            "detections, EasyOCR text extraction, and Web Speech voice output/commands. "
            "Includes mandatory camera reliability and non-distance-measurement warnings."
        ),
        "is_active": False,
        "config_json": {
            "modules": {
                "object_detection": True,
                "pose_estimation": False,
                "tracking": True,
                "activity_recognition": False,
                "ocr": True,
                "ppe_check": False,
            },
            "auto_speak_interval_seconds": 4.0,
            "ocr_enabled": True,
            "min_confidence": 0.40,
            "cooldown_seconds": 5.0,
        },
    },
    {
        "slug": "classroom_intelligence",
        "name": "Smart Classroom Intelligence",
        "tagline": "Privacy-conscious occupancy, hand-raising, and posture analytics",
        "description": (
            "Estimates room occupancy via anonymous tracking IDs, detects raised hands using "
            "pose keypoints, summarizes sitting versus standing distributions, and computes "
            "privacy-conscious aggregate classroom engagement metrics without facial recognition."
        ),
        "is_active": False,
        "config_json": {
            "modules": {
                "object_detection": True,
                "pose_estimation": True,
                "tracking": True,
                "activity_recognition": True,
                "ocr": False,
                "ppe_check": False,
            },
            "max_occupancy_threshold": 30,
            "hand_raise_angle_margin": 0.04,
            "privacy_aggregate_only": True,
            "cooldown_seconds": 6.0,
        },
    },
    {
        "slug": "human_activity",
        "name": "Human Activity Intelligence",
        "tagline": "Temporal activity classification, durations, and anomaly detection",
        "description": (
            "Tracks sitting, standing, walking, running, bending, waving, and lying-down states "
            "with movement duration tracking, GRU temporal sequence modeling (when trained), "
            "Isolation Forest anomaly scoring, and fall-like movement candidate alerts."
        ),
        "is_active": False,
        "config_json": {
            "modules": {
                "object_detection": True,
                "pose_estimation": True,
                "tracking": True,
                "activity_recognition": True,
                "ocr": False,
                "ppe_check": False,
            },
            "temporal_window_frames": 24,
            "anomaly_threshold": -0.15,
            "fall_candidate_alert": True,
            "cooldown_seconds": 6.0,
        },
    },
    {
        "slug": "multipurpose_cv",
        "name": "Multi-Purpose Computer Vision",
        "tagline": "Unified detection, pose, tracking, OCR, and configurable rules",
        "description": (
            "Combines object detection, pose landmarks, multi-person ByteTrack IDs, optional OCR, "
            "and user-configurable object watchlists and alert rules in one shared lab profile."
        ),
        "is_active": False,
        "config_json": {
            "modules": {
                "object_detection": True,
                "pose_estimation": True,
                "tracking": True,
                "activity_recognition": True,
                "ocr": True,
                "ppe_check": False,
            },
            "watchlist_labels": ["person", "cell phone", "laptop", "backpack", "bottle"],
            "alert_on_watchlist": True,
            "min_confidence": 0.40,
            "cooldown_seconds": 6.0,
        },
    },
]

DEFAULT_CONSENTS = [
    {
        "purpose": "incident_snapshots",
        "granted": False,
        "scope_description": (
            "Explicit opt-in consent required before storing a single still snapshot locally "
            "when a safety incident is triggered. Continuous video recording remains disabled."
        ),
    },
    {
        "purpose": "voice_processing",
        "granted": False,
        "scope_description": (
            "Opt-in consent to process spoken voice commands and read aloud visual assistance "
            "summaries via browser speech APIs."
        ),
    },
    {
        "purpose": "analytics_retention",
        "granted": True,
        "scope_description": (
            "Stores anonymized event counts, object labels, and aggregate activity durations "
            "locally in SQLite without biometric identifiers."
        ),
    },
]


def seed_defaults(db: Session) -> None:
    """Insert default local operator, 5 intelligence profiles, and consent ledgers."""
    existing_user = db.scalar(select(User).where(User.username == "local_operator"))
    if not existing_user:
        db.add(
            User(
                username="local_operator",
                display_name="Local Operator",
                role="administrator",
                is_active=True,
            )
        )

    existing_slugs = set(db.scalars(select(IntelligenceProfile.slug)).all())
    any_active = db.scalar(select(IntelligenceProfile).where(IntelligenceProfile.is_active.is_(True)))
    for idx, profile_data in enumerate(DEFAULT_PROFILES):
        if profile_data["slug"] not in existing_slugs:
            item = dict(profile_data)
            if any_active is not None:
                item["is_active"] = False
            elif idx == 0:
                item["is_active"] = True
            db.add(IntelligenceProfile(**item))

    existing_purposes = set(db.scalars(select(ConsentRecord.purpose)).all())
    for consent_data in DEFAULT_CONSENTS:
        if consent_data["purpose"] not in existing_purposes:
            db.add(ConsentRecord(**consent_data))

    existing_notif = db.scalar(select(NotificationSetting))
    if existing_notif is None:
        db.add(
            NotificationSetting(
                enabled=True,
                browser_notifications_enabled=False,
                sound_enabled=True,
                min_severity="LOW",
                cooldown_seconds=15.0,
                muted_cameras_json=[],
                camera_routes_json={},
            )
        )

    existing_policy = db.scalar(select(EvidencePolicy))
    if existing_policy is None:
        db.add(
            EvidencePolicy(
                snapshot_capture_enabled=False,
                retention_days=30,
                auto_purge_enabled=True,
            )
        )

    existing_cam = db.scalar(select(RegisteredCamera).where(RegisteredCamera.camera_id == "cam-primary"))
    if existing_cam is None:
        db.add(
            RegisteredCamera(
                camera_id="cam-primary",
                name="Primary Camera",
                location="Main Monitoring Zone",
                source_type="browser_webcam",
                device_index=0,
                enabled=True,
                status="idle",
            )
        )

    DEFAULT_SAFETY_PROFILES = [
        {
            "slug": "workplace_safety",
            "name": "Workplace Safety",
            "description": "Monitors restricted equipment zones, fall-like movement candidates, and stationary loitering in workshops or labs.",
            "is_active": True,
            "rules_json": {
                "fall_detection_enabled": True,
                "loitering_detection_enabled": True,
                "restricted_zone_enabled": True,
                "unusual_movement_enabled": True,
                "restricted_zone_polygon": [[0.62, 0.15], [0.96, 0.15], [0.96, 0.92], [0.62, 0.92]],
                "loitering_duration_seconds": 12.0,
                "min_consecutive_frames": 3,
                "event_confidence_threshold": 0.55,
                "fall_confidence_threshold": 0.65,
                "cooldown_seconds": 10.0,
                "unusual_speed_threshold": 0.42,
            },
            "alert_rules_json": {"min_severity": "LOW", "sound_enabled": True, "cooldown_seconds": 15.0},
        },
        {
            "slug": "campus_safety",
            "name": "Campus Safety",
            "description": "Monitors campus perimeter gates, after-hours restricted zones, and extended loitering without biometric identification.",
            "is_active": False,
            "rules_json": {
                "fall_detection_enabled": True,
                "loitering_detection_enabled": True,
                "restricted_zone_enabled": True,
                "unusual_movement_enabled": True,
                "restricted_zone_polygon": [[0.10, 0.15], [0.45, 0.15], [0.45, 0.90], [0.10, 0.90]],
                "loitering_duration_seconds": 20.0,
                "min_consecutive_frames": 4,
                "event_confidence_threshold": 0.60,
                "fall_confidence_threshold": 0.70,
                "cooldown_seconds": 12.0,
                "unusual_speed_threshold": 0.48,
            },
            "alert_rules_json": {"min_severity": "MEDIUM", "sound_enabled": True, "cooldown_seconds": 15.0},
        },
        {
            "slug": "healthcare_safety",
            "name": "Healthcare Safety",
            "description": "High-sensitivity fall-like candidate detection and bedside restricted-zone checks requiring staff verification.",
            "is_active": False,
            "rules_json": {
                "fall_detection_enabled": True,
                "loitering_detection_enabled": False,
                "restricted_zone_enabled": True,
                "unusual_movement_enabled": True,
                "restricted_zone_polygon": [[0.70, 0.10], [0.98, 0.10], [0.98, 0.95], [0.70, 0.95]],
                "loitering_duration_seconds": 30.0,
                "min_consecutive_frames": 2,
                "event_confidence_threshold": 0.50,
                "fall_confidence_threshold": 0.55,
                "cooldown_seconds": 8.0,
                "unusual_speed_threshold": 0.36,
            },
            "alert_rules_json": {"min_severity": "LOW", "sound_enabled": True, "cooldown_seconds": 10.0},
        },
        {
            "slug": "public_space_safety",
            "name": "Public Space Safety",
            "description": "Detects unusual rapid movement bursts, barrier zone crossings, and prolonged crowding/loitering across shared areas.",
            "is_active": False,
            "rules_json": {
                "fall_detection_enabled": True,
                "loitering_detection_enabled": True,
                "restricted_zone_enabled": True,
                "unusual_movement_enabled": True,
                "restricted_zone_polygon": [[0.30, 0.20], [0.70, 0.20], [0.70, 0.85], [0.30, 0.85]],
                "loitering_duration_seconds": 25.0,
                "min_consecutive_frames": 4,
                "event_confidence_threshold": 0.62,
                "fall_confidence_threshold": 0.72,
                "cooldown_seconds": 15.0,
                "unusual_speed_threshold": 0.38,
            },
            "alert_rules_json": {"min_severity": "MEDIUM", "sound_enabled": False, "cooldown_seconds": 20.0},
        },
    ]

    existing_safety_slugs = set(db.scalars(select(SafetyProfile.slug)).all())
    any_safety_active = db.scalar(select(SafetyProfile).where(SafetyProfile.is_active.is_(True)))
    for idx, sp in enumerate(DEFAULT_SAFETY_PROFILES):
        if sp["slug"] not in existing_safety_slugs:
            row = dict(sp)
            if any_safety_active is not None:
                row["is_active"] = False
            elif idx == 0:
                row["is_active"] = True
            db.add(SafetyProfile(**row))

    if db.scalar(select(DataRetentionPolicy)) is None:
        db.add(
            DataRetentionPolicy(
                audit_log_retention_days=90,
                incident_archive_days=90,
                inactive_session_retention_days=30,
                revoked_token_cleanup_enabled=True,
            )
        )

    db.commit()


def _ensure_column(target_engine, table_name: str, column_name: str, col_ddl: str) -> None:
    """Safely add a nullable column to an existing SQLite or PostgreSQL table if absent."""
    insp = inspect(target_engine)
    if not insp.has_table(table_name):
        return
    cols = {col["name"] for col in insp.get_columns(table_name)}
    if column_name not in cols:
        with target_engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {col_ddl}"))


def _ensure_index(target_engine, index_name: str, table_name: str, columns_sql: str) -> None:
    """Safely create an index if missing on SQLite or PostgreSQL."""
    with target_engine.begin() as conn:
        conn.execute(
            text(f"CREATE INDEX IF NOT EXISTS {index_name} ON {table_name} ({columns_sql})")
        )


def run_migrations(custom_engine=None) -> None:
    """Create tables idempotently via direct DB connection when set, and seed defaults."""
    settings = get_settings()
    owns_engine = False
    if custom_engine is not None:
        target_engine = custom_engine
    elif (
        settings.direct_database_url.strip()
        and settings.resolved_direct_database_url != settings.resolved_database_url
    ):
        target_engine = db_session.create_db_engine(settings.resolved_direct_database_url)
        owns_engine = True
    else:
        target_engine = db_session.engine

    try:
        Base.metadata.create_all(bind=target_engine)
        _ensure_column(target_engine, "safety_incidents", "resolution_notes", "TEXT")
        _ensure_column(target_engine, "monitoring_sessions", "camera_id", "VARCHAR(80)")
        _ensure_column(target_engine, "users", "password_hash", "VARCHAR(256)")

        # Composite query optimization indexes (compatible with both SQLite and PostgreSQL)
        _ensure_index(
            target_engine,
            "ix_safety_incidents_status_created",
            "safety_incidents",
            "status, created_at DESC",
        )
        _ensure_index(
            target_engine,
            "ix_detection_events_dedup_detected",
            "detection_events",
            "dedup_key, created_at DESC",
        )
        _ensure_index(
            target_engine,
            "ix_monitoring_sessions_camera_started",
            "monitoring_sessions",
            "camera_id, started_at DESC",
        )
        _ensure_index(
            target_engine,
            "ix_alert_notifications_cam_status_created",
            "alert_notifications",
            "camera_id, status, created_at DESC",
        )
        _ensure_index(
            target_engine,
            "ix_incident_timeline_inc_created",
            "incident_timeline",
            "incident_id, created_at ASC",
        )

        session_ctx = (
            db_session.SessionLocal()
            if (custom_engine is None and not owns_engine)
            else Session(bind=target_engine)
        )
        with session_ctx as db:
            for migration_id, desc in [
                ("20261215_0001_initial_schema", "Initial relational schema for SIGHTGUARD AI"),
                ("20261229_0002_alert_notifications", "Add alert notifications and routing settings"),
                ("20261229_0003_evidence_reporting", "Add incident timeline, resolution notes, and evidence retention"),
                ("20261229_0004_multi_camera", "Add registered cameras and camera-scoped monitoring sessions"),
                ("20261229_0005_safety_profiles", "Add four configurable safety monitoring profiles"),
                ("20261229_0006_auth_rbac", "Add user password hashing and JWT token revocation"),
                ("20261229_0007_audit_and_db_optimization", "Add security audit logs, retention/archival tables, and composite indexes"),
                ("20261229_0008_postgres_compatibility", "Add dialect-agnostic inspection and Neon pooled/direct migration support"),
            ]:
                applied = db.scalar(select(SchemaMigration).where(SchemaMigration.version == migration_id))
                if not applied:
                    db.add(SchemaMigration(version=migration_id, description=desc))
            db.commit()
            seed_defaults(db)
            logger.info(
                "Database schema and defaults initialized (%s dialect).",
                target_engine.dialect.name,
            )
    finally:
        if owns_engine:
            target_engine.dispose()
