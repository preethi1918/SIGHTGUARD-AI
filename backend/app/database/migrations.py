"""Database initialization, schema migrations, and default seed data."""

import logging

from sqlalchemy import select, text
from sqlalchemy.orm import Session

import app.database.session as db_session
from app.database.models import (
    ConsentRecord,
    EvidencePolicy,
    IntelligenceProfile,
    NotificationSetting,
    RegisteredCamera,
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

    db.commit()


def _ensure_column(target_engine, table_name: str, column_name: str, col_ddl: str) -> None:
    """Safely add a nullable column to an existing SQLite table if absent."""
    with target_engine.begin() as conn:
        cols = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()}
        if column_name not in cols:
            conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {col_ddl}"))


def run_migrations(custom_engine=None) -> None:
    """Create tables idempotently, record migrations, and seed initial records."""
    target_engine = custom_engine or db_session.engine
    Base.metadata.create_all(bind=target_engine)
    _ensure_column(target_engine, "safety_incidents", "resolution_notes", "TEXT")
    _ensure_column(target_engine, "monitoring_sessions", "camera_id", "VARCHAR(80)")

    with db_session.SessionLocal() if custom_engine is None else Session(bind=target_engine) as db:
        for migration_id, desc in [
            ("20261215_0001_initial_schema", "Initial relational schema for SIGHTGUARD AI"),
            ("20261229_0002_alert_notifications", "Add alert notifications and routing settings"),
            ("20261229_0003_evidence_reporting", "Add incident timeline, resolution notes, and evidence retention"),
            ("20261229_0004_multi_camera", "Add registered cameras and camera-scoped monitoring sessions"),
        ]:
            applied = db.scalar(select(SchemaMigration).where(SchemaMigration.version == migration_id))
            if not applied:
                db.add(SchemaMigration(version=migration_id, description=desc))
        db.commit()
        seed_defaults(db)
        logger.info("Database schema and defaults initialized.")
