"""Configurable safety monitoring profile management and live engine synchronization."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import SafetyProfile
from app.services.notification_service import notification_service
from app.vision.shared_engine import shared_vision_engine

PROHIBITED_PROFILE_TERMS = {
    "identity",
    "facial_recognition",
    "biometric",
    "emotion",
    "intent",
    "criminality",
    "gender",
    "race",
    "ethnicity",
    "age",
}


def validate_observable_only(payload: Dict[str, Any]) -> None:
    """Reject any rule attempting to infer identity, emotion, intent, or protected traits."""
    for key in payload:
        lower = key.lower()
        if any(term in lower for term in PROHIBITED_PROFILE_TERMS):
            raise ValueError(
                f"Prohibited attribute '{key}': profiles configure observable safety behaviours only."
            )


class ProfileService:
    """Persists and activates the four configurable AI safety monitoring profiles."""

    def list_profiles(self, db: Session) -> List[SafetyProfile]:
        return list(db.scalars(select(SafetyProfile).order_by(SafetyProfile.id)).all())

    def get_by_slug(self, db: Session, slug: str) -> Optional[SafetyProfile]:
        return db.scalar(select(SafetyProfile).where(SafetyProfile.slug == slug))

    def get_active(self, db: Session) -> Optional[SafetyProfile]:
        return db.scalar(select(SafetyProfile).where(SafetyProfile.is_active.is_(True)))

    def apply_profile_to_engines(self, db: Session, profile: SafetyProfile) -> None:
        """Apply a safety profile's observable behaviour and alert rules live."""
        if profile.rules_json:
            shared_vision_engine.behaviour_engine.update_config(profile.rules_json)
        if profile.alert_rules_json:
            notification_service.update_settings(
                db,
                {
                    "min_severity": profile.alert_rules_json.get("min_severity"),
                    "sound_enabled": profile.alert_rules_json.get("sound_enabled"),
                    "cooldown_seconds": profile.alert_rules_json.get("cooldown_seconds"),
                },
            )

    def select_profile(self, db: Session, slug: str) -> Optional[SafetyProfile]:
        target = self.get_by_slug(db, slug)
        if target is None:
            return None
        for row in self.list_profiles(db):
            row.is_active = row.slug == slug
        db.commit()
        db.refresh(target)
        self.apply_profile_to_engines(db, target)
        return target

    def update_profile(
        self,
        db: Session,
        slug: str,
        description: Optional[str] = None,
        rules_updates: Optional[Dict[str, Any]] = None,
        alert_updates: Optional[Dict[str, Any]] = None,
    ) -> Optional[SafetyProfile]:
        profile = self.get_by_slug(db, slug)
        if profile is None:
            return None

        if rules_updates:
            validate_observable_only(rules_updates)
            merged_rules = dict(profile.rules_json or {})
            for k, v in rules_updates.items():
                if v is not None:
                    merged_rules[k] = v
            profile.rules_json = merged_rules

        if alert_updates:
            validate_observable_only(alert_updates)
            merged_alerts = dict(profile.alert_rules_json or {})
            for k, v in alert_updates.items():
                if v is not None:
                    merged_alerts[k] = v
            profile.alert_rules_json = merged_alerts

        if description is not None:
            profile.description = description

        db.commit()
        db.refresh(profile)
        if profile.is_active:
            self.apply_profile_to_engines(db, profile)
        return profile


profile_service = ProfileService()
