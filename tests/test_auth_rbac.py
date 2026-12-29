"""Tests for authentication, JWT lifecycle, logout revocation, and 4-role RBAC enforcement."""

from __future__ import annotations

import pytest
from starlette.websockets import WebSocketDisconnect

import app.database.session as db_session
from app.core.security import create_access_token
from app.database.models import RevokedToken, SafetyIncident, User


def _register_and_token(anon_client, username: str, password: str, role: str | None = None) -> tuple[dict, str]:
    payload = {
        "username": username,
        "display_name": username.replace("_", " ").title(),
        "password": password,
    }
    if role is not None:
        payload["role"] = role
    resp = anon_client.post("/api/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"], data["access_token"]


def _login_token(anon_client, username: str, password: str) -> str:
    resp = anon_client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_registration_hashing_bootstrap_and_forced_viewer_role(anon_client):
    """Verify bootstrap registration selects admin, passwords are hashed, and later registrations default to viewer."""
    boot_before = anon_client.get("/api/auth/bootstrap-status")
    assert boot_before.status_code == 200
    assert boot_before.json()["has_registered_users"] is False

    admin_user, admin_token = _register_and_token(
        anon_client, "lead_admin", "StrongAdminPass!123", role="administrator"
    )
    assert admin_user["role"] == "administrator"
    assert "password" not in admin_user
    assert "password_hash" not in admin_user

    boot_after = anon_client.get("/api/auth/bootstrap-status")
    assert boot_after.json()["has_registered_users"] is True

    # Even if an unprivileged signup requests administrator, backend forces viewer
    escalated_attempt, viewer_token = _register_and_token(
        anon_client, "second_signup", "ViewerPass!1234", role="administrator"
    )
    assert escalated_attempt["role"] == "viewer"
    assert viewer_token != admin_token

    # Duplicate username must be rejected
    dup_resp = anon_client.post(
        "/api/auth/register",
        json={
            "username": "second_signup",
            "display_name": "Dup User",
            "password": "ViewerPass!1234",
        },
    )
    assert dup_resp.status_code == 409

    # Confirm plaintext password never sits in SQLite users table
    with db_session.SessionLocal() as db:
        db_user = db.query(User).filter(User.username == "lead_admin").one()
        assert db_user.password_hash is not None
        assert db_user.password_hash.startswith("pbkdf2_sha256$")
        assert "StrongAdminPass!123" not in db_user.password_hash


def test_login_logout_token_revocation_and_expiration(anon_client):
    """Verify login errors, logout JTI revocation, and expired JWT rejection."""
    user, token = _register_and_token(anon_client, "sec_lead", "SecPass!9876", role="administrator")

    bad_pw = anon_client.post(
        "/api/auth/login", json={"username": "sec_lead", "password": "WrongPassword!"}
    )
    assert bad_pw.status_code == 401

    me_ok = anon_client.get("/api/auth/me", headers=_auth_headers(token))
    assert me_ok.status_code == 200
    assert me_ok.json()["username"] == "sec_lead"

    # Revoke current token via logout
    logout_resp = anon_client.post("/api/auth/logout", headers=_auth_headers(token))
    assert logout_resp.status_code == 200
    assert logout_resp.json()["status"] == "logged_out"

    with db_session.SessionLocal() as db:
        assert db.query(RevokedToken).count() == 1

    # Reusing revoked token must fail with 401
    me_revoked = anon_client.get("/api/auth/me", headers=_auth_headers(token))
    assert me_revoked.status_code == 401

    # Fresh login issues a new valid token
    fresh_token = _login_token(anon_client, "sec_lead", "SecPass!9876")
    assert anon_client.get("/api/auth/me", headers=_auth_headers(fresh_token)).status_code == 200

    # Expired token must fail with 401
    expired_token, _jti, _exp = create_access_token(
        user["id"], user["username"], user["role"], expires_delta_minutes=-1
    )
    expired_resp = anon_client.get("/api/auth/me", headers=_auth_headers(expired_token))
    assert expired_resp.status_code == 401


def test_unauthenticated_rest_and_websocket_rejected(anon_client):
    """Verify protected REST endpoints return 401 and unauthenticated WebSockets close with 1008."""
    assert anon_client.get("/api/health").status_code == 200
    assert anon_client.get("/api/system/capabilities").status_code == 200

    for path in (
        "/api/cameras",
        "/api/analytics/overview",
        "/api/behaviour/incidents",
        "/api/profiles",
        "/api/notifications",
        "/api/auth/me",
    ):
        assert anon_client.get(path).status_code == 401

    # Unauthenticated WebSocket connection must be refused
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with anon_client.websocket_connect("/ws/stream"):
            pass
    assert exc_info.value.code == 1008


def test_four_role_rbac_enforcement_across_endpoints(anon_client):
    """Test Administrator, Security Manager, Monitoring Operator, and Viewer permissions end-to-end."""
    admin_user, admin_token = _register_and_token(
        anon_client, "rbac_admin", "AdminPass!123", role="administrator"
    )
    mgr_user, _ = _register_and_token(anon_client, "rbac_mgr", "MgrPass!1234")
    op_user, _ = _register_and_token(anon_client, "rbac_op", "OpPass!12345")
    viewer_user, viewer_token = _register_and_token(anon_client, "rbac_view", "ViewPass!123")

    # Promote manager & operator via admin endpoint
    r1 = anon_client.patch(
        f"/api/auth/users/{mgr_user['id']}/role",
        json={"role": "security_manager"},
        headers=_auth_headers(admin_token),
    )
    assert r1.status_code == 200 and r1.json()["role"] == "security_manager"

    r2 = anon_client.patch(
        f"/api/auth/users/{op_user['id']}/role",
        json={"role": "monitoring_operator"},
        headers=_auth_headers(admin_token),
    )
    assert r2.status_code == 200 and r2.json()["role"] == "monitoring_operator"

    mgr_token = _login_token(anon_client, "rbac_mgr", "MgrPass!1234")
    op_token = _login_token(anon_client, "rbac_op", "OpPass!12345")

    # Create a camera (admin only) and a seeded incident in SQLite for lifecycle RBAC tests
    cam_payload = {
        "camera_id": "rbac-cam-1",
        "name": "RBAC Gate Cam",
        "location": "South Gate",
        "source_type": "synthetic_test",
    }
    assert anon_client.post("/api/cameras", json=cam_payload, headers=_auth_headers(viewer_token)).status_code == 403
    assert anon_client.post("/api/cameras", json=cam_payload, headers=_auth_headers(op_token)).status_code == 403
    assert anon_client.post("/api/cameras", json=cam_payload, headers=_auth_headers(mgr_token)).status_code == 403
    cam_created = anon_client.post("/api/cameras", json=cam_payload, headers=_auth_headers(admin_token))
    assert cam_created.status_code == 201

    with db_session.SessionLocal() as db:
        inc = SafetyIncident(
            profile_slug="workplace_safety",
            incident_type="restricted_zone_entry",
            severity="HIGH",
            status="open",
            summary="RBAC test incident",
            requires_verification=True,
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        incident_id = inc.id

    # 1. Viewer: read allowed, operational & report exports & config denied (403)
    assert anon_client.get("/api/analytics/overview", headers=_auth_headers(viewer_token)).status_code == 200
    assert anon_client.get("/api/analytics/report.csv", headers=_auth_headers(viewer_token)).status_code == 403
    assert anon_client.get("/api/incidents/export.csv", headers=_auth_headers(viewer_token)).status_code == 403
    assert anon_client.post("/api/cameras/rbac-cam-1/start", headers=_auth_headers(viewer_token)).status_code == 403
    assert (
        anon_client.post(
            f"/api/behaviour/incidents/{incident_id}/acknowledge",
            json={"acknowledged_by": "rbac_view"},
            headers=_auth_headers(viewer_token),
        ).status_code
        == 403
    )
    assert anon_client.get("/api/auth/users", headers=_auth_headers(viewer_token)).status_code == 403

    # Viewer WebSocket stream denied (1008)
    with pytest.raises(WebSocketDisconnect) as ws_err:
        with anon_client.websocket_connect(f"/ws/stream?token={viewer_token}"):
            pass
    assert ws_err.value.code == 1008

    # 2. Monitoring Operator: start/stop camera, view reports, acknowledge incident; denied resolve & config & camera disable
    assert anon_client.get("/api/analytics/report.csv", headers=_auth_headers(op_token)).status_code == 200
    assert anon_client.get(f"/api/incidents/{incident_id}/report.pdf", headers=_auth_headers(op_token)).status_code == 200
    assert anon_client.post("/api/cameras/rbac-cam-1/start", headers=_auth_headers(op_token)).status_code == 200
    assert anon_client.post("/api/cameras/rbac-cam-1/stop", headers=_auth_headers(op_token)).status_code == 200
    assert (
        anon_client.post(
            f"/api/behaviour/incidents/{incident_id}/acknowledge",
            json={"acknowledged_by": "rbac_op"},
            headers=_auth_headers(op_token),
        ).status_code
        == 200
    )
    assert (
        anon_client.post(
            f"/api/behaviour/incidents/{incident_id}/resolve",
            headers=_auth_headers(op_token),
        ).status_code
        == 403
    )
    assert (
        anon_client.post(
            "/api/profiles/workplace_safety/select",
            headers=_auth_headers(op_token),
        ).status_code
        == 403
    )
    assert anon_client.post("/api/cameras/rbac-cam-1/disable", headers=_auth_headers(op_token)).status_code == 403

    # Operator WebSocket stream allowed via ?token=...
    with anon_client.websocket_connect(f"/ws/stream?token={op_token}") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "status"

    # 3. Security Manager: update config, select profile, resolve incident; denied user role changes
    assert (
        anon_client.post(
            "/api/profiles/campus_safety/select",
            headers=_auth_headers(mgr_token),
        ).status_code
        == 200
    )
    assert (
        anon_client.post(
            f"/api/behaviour/incidents/{incident_id}/resolve",
            headers=_auth_headers(mgr_token),
        ).status_code
        == 200
    )
    assert (
        anon_client.patch(
            f"/api/auth/users/{viewer_user['id']}/role",
            json={"role": "monitoring_operator"},
            headers=_auth_headers(mgr_token),
        ).status_code
        == 403
    )

    # 4. Administrator: self-disable rejected (400); disabling viewer blocks login (403)
    assert (
        anon_client.patch(
            f"/api/auth/users/{admin_user['id']}/status",
            json={"is_active": False},
            headers=_auth_headers(admin_token),
        ).status_code
        == 400
    )
    assert (
        anon_client.patch(
            f"/api/auth/users/{viewer_user['id']}/status",
            json={"is_active": False},
            headers=_auth_headers(admin_token),
        ).status_code
        == 200
    )
    disabled_login = anon_client.post(
        "/api/auth/login", json={"username": "rbac_view", "password": "ViewPass!123"}
    )
    assert disabled_login.status_code == 403
