"""Tests for Commit 8 configurable AI safety profiles and ethical rules."""

from app.services.notification_service import notification_service
from app.vision.shared_engine import shared_vision_engine


def test_four_safety_profiles_seeded_and_switch_synchronizes_engines(isolated_app):
    res = isolated_app.get("/api/profiles")
    assert res.status_code == 200
    profiles = res.json()
    slugs = [p["slug"] for p in profiles]
    assert slugs == [
        "workplace_safety",
        "campus_safety",
        "healthcare_safety",
        "public_space_safety",
    ]
    assert profiles[0]["is_active"] is True

    # Activate Healthcare Safety -> applies lower fall_confidence_threshold & disables loitering live
    sel = isolated_app.post("/api/profiles/healthcare_safety/select")
    assert sel.status_code == 200
    assert sel.json()["is_active"] is True
    assert shared_vision_engine.behaviour_engine.config.fall_confidence_threshold == 0.55
    assert shared_vision_engine.behaviour_engine.config.loitering_detection_enabled is False

    # Activate Public Space Safety -> syncs notification sound_enabled=False and min_severity=MEDIUM
    pub = isolated_app.post("/api/profiles/public_space_safety/select")
    assert pub.status_code == 200
    notif_cfg = isolated_app.get("/api/notifications/settings").json()
    assert notif_cfg["min_severity"] == "MEDIUM"
    assert notif_cfg["sound_enabled"] is False
    notification_service.reset_cooldowns()


def test_profile_persistence_and_prohibited_inference_rejection(isolated_app):
    upd = isolated_app.put(
        "/api/profiles/workplace_safety",
        json={
            "rules_json": {"loitering_duration_seconds": 18.0, "unusual_speed_threshold": 0.51},
            "alert_rules_json": {"min_severity": "HIGH"},
        },
    )
    assert upd.status_code == 200
    assert upd.json()["rules_json"]["loitering_duration_seconds"] == 18.0
    assert upd.json()["alert_rules_json"]["min_severity"] == "HIGH"

    # Prohibited non-observable attributes must be rejected
    for forbidden_key in ("emotion_score", "facial_recognition_enabled", "criminal_intent"):
        bad = isolated_app.put(
            "/api/profiles/campus_safety",
            json={"rules_json": {forbidden_key: True}},
        )
        assert bad.status_code == 422
