"""Modular human activity classification foundation driven by pose & motion features."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List


ACTIVITY_LABELS = (
    "sitting",
    "standing",
    "walking",
    "running",
    "bending",
    "waving",
    "lying_down",
)


@dataclass
class ActivityPrediction:
    """Structured activity estimate with explicit provenance and verification flags."""

    label: str
    confidence: float
    is_fall_candidate: bool = False
    requires_verification: bool = False
    model_source: str = "pose_kinematic_rules"
    reasons: List[str] = field(default_factory=list)


class BaseActivityClassifier(ABC):
    """Abstract base interface for kinematic and temporal activity classifiers."""

    @abstractmethod
    def classify(
        self,
        posture: Dict[str, Any],
        movement: Dict[str, float],
    ) -> ActivityPrediction:
        """Classify current subject activity from posture and movement descriptors."""


class KinematicActivityClassifier(BaseActivityClassifier):
    """Deterministic biomechanical posture/motion classifier (transparent baseline)."""

    def classify(
        self,
        posture: Dict[str, Any],
        movement: Dict[str, float],
    ) -> ActivityPrediction:
        torso_tilt = float(posture.get("torso_tilt_deg", 0.0))
        knee_angle = posture.get("avg_knee_angle_deg")
        aspect_ratio = float(posture.get("bbox_aspect_ratio", 0.5))
        hand_raised = bool(posture.get("hand_raised", False))
        hip_y = float(posture.get("hip_center_y", 0.5))
        speed = float(movement.get("center_speed", 0.0))
        vert_vel = float(movement.get("vertical_hip_velocity", 0.0))

        reasons: List[str] = []

        # 1. Horizontal posture or rapid downward collapse -> lying_down / fall-like candidate
        if torso_tilt >= 62.0 or (aspect_ratio >= 1.35 and hip_y >= 0.55):
            reasons.append(f"torso_tilt={torso_tilt}deg, aspect_ratio={aspect_ratio}")
            is_fall = vert_vel >= 0.35 or (torso_tilt >= 70.0 and hip_y >= 0.60)
            if is_fall:
                reasons.append(f"rapid_descent_or_floor_level(vert_vel={vert_vel})")
            return ActivityPrediction(
                label="lying_down",
                confidence=0.82 if torso_tilt >= 62.0 else 0.72,
                is_fall_candidate=is_fall,
                requires_verification=is_fall,
                model_source="pose_kinematic_rules",
                reasons=reasons,
            )

        # 2. High-speed locomotion -> running vs walking
        if speed >= 0.45:
            reasons.append(f"high_horizontal_speed={speed}/s")
            return ActivityPrediction(
                label="running",
                confidence=0.76,
                is_fall_candidate=False,
                model_source="pose_kinematic_rules",
                reasons=reasons,
            )

        if speed >= 0.14:
            reasons.append(f"moderate_locomotion_speed={speed}/s")
            return ActivityPrediction(
                label="walking",
                confidence=0.75,
                is_fall_candidate=False,
                model_source="pose_kinematic_rules",
                reasons=reasons,
            )

        # 3. Hand / arm raised while relatively stationary -> waving
        if hand_raised and torso_tilt < 35.0:
            reasons.append("wrist_elevated_above_shoulder")
            return ActivityPrediction(
                label="waving",
                confidence=0.78,
                is_fall_candidate=False,
                model_source="pose_kinematic_rules",
                reasons=reasons,
            )

        # 4. Forward torso flexion -> bending
        if 32.0 <= torso_tilt < 62.0:
            reasons.append(f"forward_torso_flexion={torso_tilt}deg")
            return ActivityPrediction(
                label="bending",
                confidence=0.77,
                is_fall_candidate=False,
                model_source="pose_kinematic_rules",
                reasons=reasons,
            )

        # 5. Flexed knees with upright torso -> sitting
        if knee_angle is not None and float(knee_angle) <= 125.0 and torso_tilt < 32.0:
            reasons.append(f"flexed_knee_angle={knee_angle}deg")
            return ActivityPrediction(
                label="sitting",
                confidence=0.81,
                is_fall_candidate=False,
                model_source="pose_kinematic_rules",
                reasons=reasons,
            )

        # 6. Default upright stationary posture -> standing
        reasons.append(f"upright_torso={torso_tilt}deg")
        return ActivityPrediction(
            label="standing",
            confidence=0.80 if knee_angle is None or float(knee_angle) > 135.0 else 0.70,
            is_fall_candidate=False,
            model_source="pose_kinematic_rules",
            reasons=reasons,
        )
