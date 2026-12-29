"""Geometric posture, joint-angle, and movement analysis from pose landmarks."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple


# Key MediaPipe Pose landmark indices (BlazePose 33-keypoint topology)
NOSE = 0
LEFT_SHOULDER = 11
RIGHT_SHOULDER = 12
LEFT_ELBOW = 13
RIGHT_ELBOW = 14
LEFT_WRIST = 15
RIGHT_WRIST = 16
LEFT_HIP = 23
RIGHT_HIP = 24
LEFT_KNEE = 25
RIGHT_KNEE = 26
LEFT_ANKLE = 27
RIGHT_ANKLE = 28


def compute_angle_degrees(
    a: Tuple[float, float],
    b: Tuple[float, float],
    c: Tuple[float, float],
) -> float:
    """Compute interior angle ABC in degrees in [0, 180]."""
    bax = a[0] - b[0]
    bay = a[1] - b[1]
    bcx = c[0] - b[0]
    bcy = c[1] - b[1]
    mag_ba = math.hypot(bax, bay)
    mag_bc = math.hypot(bcx, bcy)
    if mag_ba < 1e-6 or mag_bc < 1e-6:
        return 180.0
    cos_val = (bax * bcx + bay * bcy) / (mag_ba * mag_bc)
    cos_val = max(-1.0, min(1.0, cos_val))
    return round(math.degrees(math.acos(cos_val)), 2)


def _lm_point(landmarks: List[Dict[str, float]], idx: int) -> Optional[Dict[str, float]]:
    if 0 <= idx < len(landmarks):
        return landmarks[idx]
    return None


def _is_visible(lm: Optional[Dict[str, float]], min_vis: float = 0.25) -> bool:
    if lm is None:
        return False
    vis = lm.get("visibility", 1.0)
    pres = lm.get("presence", 1.0)
    return max(vis, pres) >= min_vis


def analyze_posture(
    landmarks: List[Dict[str, float]],
    bbox: List[int],
    frame_width: int,
    frame_height: int,
) -> Dict[str, Any]:
    """Compute deterministic biomechanical posture metrics from 33 pose landmarks."""
    l_sh = _lm_point(landmarks, LEFT_SHOULDER)
    r_sh = _lm_point(landmarks, RIGHT_SHOULDER)
    l_hip = _lm_point(landmarks, LEFT_HIP)
    r_hip = _lm_point(landmarks, RIGHT_HIP)
    l_knee = _lm_point(landmarks, LEFT_KNEE)
    r_knee = _lm_point(landmarks, RIGHT_KNEE)
    l_ank = _lm_point(landmarks, LEFT_ANKLE)
    r_ank = _lm_point(landmarks, RIGHT_ANKLE)
    l_wrist = _lm_point(landmarks, LEFT_WRIST)
    r_wrist = _lm_point(landmarks, RIGHT_WRIST)

    # Shoulder & hip midpoints (normalized [0, 1])
    shoulders = [p for p in (l_sh, r_sh) if _is_visible(p)]
    hips = [p for p in (l_hip, r_hip) if _is_visible(p)]

    shoulder_mid: Optional[Tuple[float, float]] = None
    if shoulders:
        shoulder_mid = (
            sum(p["x"] for p in shoulders) / len(shoulders),
            sum(p["y"] for p in shoulders) / len(shoulders),
        )

    hip_mid: Optional[Tuple[float, float]] = None
    if hips:
        hip_mid = (
            sum(p["x"] for p in hips) / len(hips),
            sum(p["y"] for p in hips) / len(hips),
        )

    # Torso inclination relative to vertical (0 deg = upright, 90 deg = horizontal)
    torso_tilt_deg = 0.0
    if shoulder_mid and hip_mid:
        dx = shoulder_mid[0] - hip_mid[0]
        dy = hip_mid[1] - shoulder_mid[1]  # positive when shoulders above hips
        torso_tilt_deg = round(math.degrees(math.atan2(abs(dx), max(1e-5, abs(dy)))), 2)
        if dy < -0.02:
            torso_tilt_deg = round(180.0 - torso_tilt_deg, 2)

    # Knee flexion angles (180 deg = straight leg, ~90 deg = seated/squatting)
    knee_angles: List[float] = []
    left_knee_angle: Optional[float] = None
    right_knee_angle: Optional[float] = None

    if _is_visible(l_hip) and _is_visible(l_knee) and _is_visible(l_ank):
        assert l_hip is not None and l_knee is not None and l_ank is not None
        left_knee_angle = compute_angle_degrees(
            (l_hip["x"], l_hip["y"]),
            (l_knee["x"], l_knee["y"]),
            (l_ank["x"], l_ank["y"]),
        )
        knee_angles.append(left_knee_angle)

    if _is_visible(r_hip) and _is_visible(r_knee) and _is_visible(r_ank):
        assert r_hip is not None and r_knee is not None and r_ank is not None
        right_knee_angle = compute_angle_degrees(
            (r_hip["x"], r_hip["y"]),
            (r_knee["x"], r_knee["y"]),
            (r_ank["x"], r_ank["y"]),
        )
        knee_angles.append(right_knee_angle)

    avg_knee_angle = round(sum(knee_angles) / len(knee_angles), 2) if knee_angles else None

    # Wrist elevation relative to shoulder (image y increases downward)
    left_wrist_raised = bool(
        _is_visible(l_wrist)
        and _is_visible(l_sh)
        and l_wrist is not None
        and l_sh is not None
        and l_wrist["y"] < (l_sh["y"] - 0.04)
    )
    right_wrist_raised = bool(
        _is_visible(r_wrist)
        and _is_visible(r_sh)
        and r_wrist is not None
        and r_sh is not None
        and r_wrist["y"] < (r_sh["y"] - 0.04)
    )

    bw = max(1, bbox[2] - bbox[0])
    bh = max(1, bbox[3] - bbox[1])
    aspect_ratio = round(bw / float(bh), 3)

    center_x_norm = round(((bbox[0] + bbox[2]) * 0.5) / max(1, frame_width), 4)
    center_y_norm = round(((bbox[1] + bbox[3]) * 0.5) / max(1, frame_height), 4)

    return {
        "torso_tilt_deg": torso_tilt_deg,
        "left_knee_angle_deg": left_knee_angle,
        "right_knee_angle_deg": right_knee_angle,
        "avg_knee_angle_deg": avg_knee_angle,
        "left_wrist_raised": left_wrist_raised,
        "right_wrist_raised": right_wrist_raised,
        "hand_raised": left_wrist_raised or right_wrist_raised,
        "hip_center_y": round(hip_mid[1], 4) if hip_mid else center_y_norm,
        "shoulder_center_y": round(shoulder_mid[1], 4) if shoulder_mid else center_y_norm,
        "bbox_aspect_ratio": aspect_ratio,
        "center_x_norm": center_x_norm,
        "center_y_norm": center_y_norm,
    }


class MovementAnalyzer:
    """Computes frame-to-frame normalized displacement and vertical hip velocity."""

    def __init__(self) -> None:
        self._prev_by_subject: Dict[int, Tuple[float, float, float, float]] = {}

    def update(self, subject_idx: int, posture: Dict[str, Any], now_ts: float) -> Dict[str, float]:
        """Compute instantaneous center speed and vertical hip drop rate (norm units/sec)."""
        cx = float(posture.get("center_x_norm", 0.5))
        cy = float(posture.get("center_y_norm", 0.5))
        hip_y = float(posture.get("hip_center_y", cy))

        prev = self._prev_by_subject.get(subject_idx)
        self._prev_by_subject[subject_idx] = (cx, cy, hip_y, now_ts)

        if prev is None:
            return {"center_speed": 0.0, "vertical_hip_velocity": 0.0}

        px, py, prev_hip_y, prev_ts = prev
        dt = max(1e-3, now_ts - prev_ts)
        if dt > 2.5:
            return {"center_speed": 0.0, "vertical_hip_velocity": 0.0}

        dist = math.hypot(cx - px, cy - py)
        center_speed = round(dist / dt, 4)
        # Positive vertical_hip_velocity means hips moved downward in image frame
        vertical_hip_velocity = round((hip_y - prev_hip_y) / dt, 4)
        return {
            "center_speed": center_speed,
            "vertical_hip_velocity": vertical_hip_velocity,
        }

    def reset(self) -> None:
        """Clear movement history."""
        self._prev_by_subject.clear()
