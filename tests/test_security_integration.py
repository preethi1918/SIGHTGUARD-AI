"""Comprehensive end-to-end integration and security coverage (Commit 14)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings, get_settings
import app.database.session as db_session
from app.database.models import IncidentEvidence, SafetyIncident
from app.detection.pose_estimator import PoseEstimateBatch, PoseEstimationItem
from app.services.evidence_service import evidence_service
from app.vision.shared_engine import shared_vision_engine


def _standing_pose_in_zone(x_norm: float = 0.5, y_norm: float = 0.5) -> PoseEstimationItem:
    lms = []
    for idx in range(33):
        if idx in (11, 12):
            lms.append({"x": x_norm, "y": y_norm - 0.12, "z": 0.0, "visibility": 0.95})
        elif idx in (23, 24):
            lms.append({"x": x_norm, "y": y_norm, "z": 0.0, "visibility": 0.95})
        elif idx in (15, 16):
            lms.append({"x": x_norm + 0.05, "y": y_norm - 0.05, "z": 0.0, "visibility": 0.9})
        else:
            lms.append({"x": x_norm, "y": y_norm + 0.1, "z": 0.0, "visibility": 0.9})
    return PoseEstimationItem(
        person_index=0,
        bbox=[180, 100, 320, 360],
        confidence=0.92,
        landmarks=lms,
    )


def _encode_synthetic_jpeg(width: int = 320, height: int = 240) -> bytes:
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", frame)
    assert ok
    return buf.tobytes()


def test_end_to_end_pipeline_ws_auth_multi_camera_incident_and_privacy(
    anon_client, tmp_path, monkeypatch
):
    """End-to-end test: CORS, WS auth, multi-cam isolation, temporal incident, PDF/CSV, privacy."""
    ev_dir = tmp_path / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("EVIDENCE_DIR", str(ev_dir))
    get_settings.cache_clear()

    # 1. CORS verification (allowed Vite origin vs disallowed origin)
    cors_ok = anon_client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert cors_ok.status_code == 200
    assert cors_ok.headers.get("access-control-allow-origin") == "http://localhost:5173"

    cors_bad = anon_client.options(
        "/api/health",
        headers={
            "Origin": "https://malicious.example.invalid",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert cors_bad.headers.get("access-control-allow-origin") is None

    # 2. Register administrator, operator, and viewer accounts
    reg_admin = anon_client.post(
        "/api/auth/register",
        json={
            "username": "sec_admin",
            "display_name": "Security Admin",
            "password": "AdminPassword!987",
            "role": "administrator",
        },
    )
    assert reg_admin.status_code == 201
    admin_tok = reg_admin.json()["access_token"]
    admin_hdrs = {"Authorization": f"Bearer {admin_tok}"}

    reg_op = anon_client.post(
        "/api/auth/register",
        json={
            "username": "sec_op",
            "display_name": "Operator",
            "password": "OpPassword!98765",
        },
    )
    assert reg_op.status_code == 201
    op_id = reg_op.json()["user"]["id"]
    assert (
        anon_client.patch(
            f"/api/auth/users/{op_id}/role",
            json={"role": "monitoring_operator"},
            headers=admin_hdrs,
        ).status_code
        == 200
    )
    op_tok = anon_client.post(
        "/api/auth/login",
        json={"username": "sec_op", "password": "OpPassword!98765"},
    ).json()["access_token"]
    op_hdrs = {"Authorization": f"Bearer {op_tok}"}

    reg_view = anon_client.post(
        "/api/auth/register",
        json={
            "username": "sec_viewer",
            "display_name": "Viewer",
            "password": "ViewPassword!123",
        },
    )
    viewer_tok = reg_view.json()["access_token"]

    # 3. Tampered JWT rejection on REST & WebSocket
    tampered_tok = op_tok[:-4] + ("aaaa" if not op_tok.endswith("aaaa") else "bbbb")
    assert (
        anon_client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered_tok}"}).status_code
        == 401
    )
    with pytest.raises(WebSocketDisconnect) as ws_err:
        with anon_client.websocket_connect(f"/ws/stream/sec-cam-a?token={tampered_tok}"):
            pass
    assert ws_err.value.code == 1008

    with pytest.raises(WebSocketDisconnect) as ws_view_err:
        with anon_client.websocket_connect(f"/ws/stream/sec-cam-a?token={viewer_tok}"):
            pass
    assert ws_view_err.value.code == 1008

    # 4. Register two cameras & configure restricted zone with 2-frame verification
    for cid in ("sec-cam-a", "sec-cam-b"):
        assert (
            anon_client.post(
                "/api/cameras",
                json={
                    "camera_id": cid,
                    "name": f"Camera {cid}",
                    "location": "North Vault" if cid.endswith("a") else "East Hall",
                    "source_type": "browser_webcam",
                },
                headers=admin_hdrs,
            ).status_code
            == 201
        )

    assert (
        anon_client.post(
            "/api/behaviour/config",
            json={
                "restricted_zone_enabled": True,
                "restricted_zone_polygon": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]],
                "min_consecutive_frames": 2,
                "event_confidence_threshold": 0.4,
                "cooldown_seconds": 30.0,
            },
            headers=admin_hdrs,
        ).status_code
        == 200
    )

    shared_vision_engine.behaviour_engine.reset_state()
    monkeypatch.setattr(
        shared_vision_engine.pose_estimator,
        "estimate",
        lambda _frame: PoseEstimateBatch(
            poses=[_standing_pose_in_zone(0.5, 0.5)],
            model_loaded=True,
            status="ready",
        ),
    )
    monkeypatch.setattr(shared_vision_engine.pose_estimator, "model_loaded", True)
    monkeypatch.setattr(shared_vision_engine.pose_estimator, "status", "ready")

    # Send synthetic JPEG frames over authorized multi-camera WebSocket on sec-cam-a
    jpeg_bytes = _encode_synthetic_jpeg()
    last_frame_payload = None
    with anon_client.websocket_connect(f"/ws/stream/sec-cam-a?token={op_tok}") as ws:
        status_msg = ws.receive_json()
        assert status_msg["type"] == "status"
        for _ in range(3):
            ws.send_bytes(jpeg_bytes)
            msg = ws.receive_json()
            if msg.get("type") == "frame":
                last_frame_payload = msg

    assert last_frame_payload is not None
    assert last_frame_payload["camera_id"] == "sec-cam-a"
    assert last_frame_payload["person_count"] == 1

    # 5. Privacy check: zero continuous video files and zero unconsented snapshots on disk
    video_exts = (".mp4", ".avi", ".mov", ".mkv")
    assert not any(p.suffix.lower() in video_exts for p in tmp_path.rglob("*"))
    assert list(ev_dir.glob("*.jpg")) == []

    # 6. Camera-scoped incidents exist only on sec-cam-a (isolated from sec-cam-b)
    inc_a = anon_client.get("/api/cameras/sec-cam-a/incidents", headers=op_hdrs).json()
    inc_b = anon_client.get("/api/cameras/sec-cam-b/incidents", headers=op_hdrs).json()
    assert len(inc_a) >= 1
    assert inc_b == []
    inc_id = inc_a[0]["id"]

    # Unreadable WS binary payload produces error JSON without crashing socket
    with anon_client.websocket_connect(f"/ws/stream?token={op_tok}") as ws_main:
        _ = ws_main.receive_json()
        ws_main.send_bytes(b"not-a-valid-image")
        err_msg = ws_main.receive_json()
        assert err_msg["type"] == "error"

    # 7. Incident lifecycle & report exports
    assert (
        anon_client.post(
            f"/api/incidents/{inc_id}/notes",
            json={"resolution_notes": "Operator verified boundary crossing", "actor": "sec_op"},
            headers=op_hdrs,
        ).status_code
        == 200
    )
    assert (
        anon_client.post(
            f"/api/incidents/{inc_id}/resolve",
            headers=op_hdrs,
        ).status_code
        == 403
    )
    resolved_resp = anon_client.post(
        f"/api/incidents/{inc_id}/resolve",
        json={"resolution_notes": "Resolved cleanly by admin", "actor": "sec_admin"},
        headers=admin_hdrs,
    )
    assert resolved_resp.status_code == 200
    assert resolved_resp.json()["status"] == "resolved"

    pdf_resp = anon_client.get(f"/api/incidents/{inc_id}/report.pdf", headers=op_hdrs)
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-1.4")

    # 8. Path traversal guard on IncidentEvidence file lookup
    with db_session.SessionLocal() as db:
        rogue_ev = IncidentEvidence(
            incident_id=inc_id,
            consent_id=None,
            file_path="../../secrets_traversal.jpg",
            mime_type="image/jpeg",
            file_size_bytes=10,
            sha256_hash="0" * 64,
            purpose="incident_snapshots",
        )
        db.add(rogue_ev)
        db.commit()
        db.refresh(rogue_ev)
        assert evidence_service.get_safe_evidence_file(db, rogue_ev.id) is None

    get_settings.cache_clear()


def test_input_validation_and_injection_hardening(isolated_app):
    """Verify strict request schema validation, prohibited rule blocking, SQLi safety, and CSV escaping."""
    # Weak password & malformed username
    assert (
        isolated_app.post(
            "/api/auth/register",
            json={"username": "../bad", "display_name": "Bad", "password": "short"},
        ).status_code
        == 422
    )

    # Out-of-bounds polygon coordinates
    assert (
        isolated_app.post(
            "/api/behaviour/config",
            json={"restricted_zone_polygon": [[1.4, 0.2], [0.5, 0.2], [0.5, 0.5]]},
        ).status_code
        == 422
    )

    # Invalid confidence threshold > 1.0
    assert (
        isolated_app.post(
            "/api/vision/config",
            json={"confidence_threshold": 1.8},
        ).status_code
        == 422
    )

    # Prohibited biometric / emotion characteristics inside safety profile
    assert (
        isolated_app.put(
            "/api/profiles/workplace_safety",
            json={"rules_json": {"facial_recognition": True, "emotion_detection": True}},
        ).status_code
        == 422
    )

    # SQL injection attempt on filter parameter must not execute or fail
    sqli_resp = isolated_app.get(
        "/api/behaviour/incidents", params={"status": "open' OR '1'='1"}
    )
    assert sqli_resp.status_code == 200
    assert sqli_resp.json() == []

    # CSV formula injection neutralization (=CMD|...)
    with db_session.SessionLocal() as db:
        inc = SafetyIncident(
            profile_slug="workplace_safety",
            incident_type="restricted_zone_entry",
            severity="HIGH",
            status="open",
            summary="Formula check",
            resolution_notes="=CMD|' /C calc'!A0",
        )
        db.add(inc)
        db.commit()

    csv_resp = isolated_app.get("/api/incidents/export.csv")
    assert csv_resp.status_code == 200
    assert "'=CMD|" in csv_resp.text


def test_production_jwt_secret_guard_and_clean_error_responses(isolated_app):
    """Verify production requires strong JWT secret and missing resources return JSON 404."""
    with pytest.raises(RuntimeError):
        Settings(app_env="production", jwt_secret_key="too-short").get_jwt_secret()

    valid_prod = Settings(
        app_env="production", jwt_secret_key="a-very-strong-production-secret-32chars"
    )
    assert valid_prod.get_jwt_secret() == "a-very-strong-production-secret-32chars"

    for missing_path in (
        "/api/incidents/999999",
        "/api/cameras/nonexistent-cam/incidents",
        "/api/evidence/999999/file",
    ):
        resp = isolated_app.get(missing_path)
        assert resp.status_code == 404
        assert "detail" in resp.json()
