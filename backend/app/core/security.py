"""Password hashing (PBKDF2-HMAC-SHA256), HS256 JWT tokens, and FastAPI RBAC guards."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
from typing import Any, Dict, Optional, Tuple
import uuid

from fastapi import Depends, HTTPException, Query, Security, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import RevokedToken, User
from app.database.session import get_db

ROLES = ("administrator", "security_manager", "monitoring_operator", "viewer")
OPERATIONAL_ROLES = ("administrator", "security_manager", "monitoring_operator")
MANAGEMENT_ROLES = ("administrator", "security_manager")
ADMIN_ROLES = ("administrator",)

_bearer_scheme = HTTPBearer(auto_error=False)
_PBKDF2_ITERATIONS = 200_000


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with random 16-byte salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    """Verify password against stored PBKDF2 hash using constant-time comparison."""
    if not stored_hash or not password:
        return False
    try:
        scheme, iter_str, salt_hex, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(candidate, expected)
    except Exception:
        return False


def create_access_token(
    user_id: int,
    username: str,
    role: str,
    expires_delta_minutes: Optional[int] = None,
) -> Tuple[str, str, datetime]:
    """Create a signed HS256 JWT access token with unique JTI and expiration."""
    settings = get_settings()
    secret = settings.get_jwt_secret().encode("utf-8")
    now = datetime.now(timezone.utc)
    minutes = (
        int(expires_delta_minutes)
        if expires_delta_minutes is not None
        else int(settings.jwt_expire_minutes)
    )
    exp_dt = now + timedelta(minutes=minutes)
    jti = uuid.uuid4().hex

    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload_dict = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp_dt.timestamp()),
        "jti": jti,
    }
    payload = _b64url_encode(json.dumps(payload_dict, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}", jti, exp_dt


def decode_access_token(token: str) -> Dict[str, Any]:
    """Verify HS256 signature and expiration of a JWT token."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed JWT structure.")
        header_b64, payload_b64, sig_b64 = parts
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if header.get("alg") != "HS256":
            raise ValueError("Unsupported JWT algorithm.")

        secret = get_settings().get_jwt_secret().encode("utf-8")
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError("Invalid JWT signature.")

        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        exp = int(payload.get("exp", 0))
        if exp <= int(datetime.now(timezone.utc).timestamp()):
            raise ValueError("JWT token has expired.")
        if not payload.get("sub") or not payload.get("jti"):
            raise ValueError("JWT missing required claims.")
        return payload
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Invalid access token.") from exc


def resolve_user_from_token(token: str, db: Session) -> User:
    """Decode token, verify it has not been revoked, and load active User."""
    try:
        payload = decode_access_token(token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    jti = str(payload["jti"])
    revoked = db.scalar(select(RevokedToken).where(RevokedToken.jti == jti))
    if revoked is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or missing.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(_bearer_scheme),
    token_param: Optional[str] = Query(default=None, alias="token"),
    db: Session = Depends(get_db),
) -> User:
    """FastAPI dependency extracting Bearer token (or ?token fallback) and resolving User."""
    raw_token = credentials.credentials if credentials is not None else token_param
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return resolve_user_from_token(raw_token, db)


def get_current_token_payload(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(_bearer_scheme),
) -> Dict[str, Any]:
    """Extract raw verified JWT claims for logout revocation."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return decode_access_token(credentials.credentials)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def require_roles(*allowed_roles: str):
    """Build a FastAPI dependency enforcing membership in allowed_roles."""

    def _guard(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' lacks permission for this action.",
            )
        return current_user

    return _guard


def authenticate_websocket(
    websocket: WebSocket,
    db: Session,
    allowed_roles: Tuple[str, ...] = OPERATIONAL_ROLES,
) -> Optional[User]:
    """Validate WebSocket JWT token from query parameter or Authorization header."""
    raw_token = websocket.query_params.get("token")
    if not raw_token:
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            raw_token = auth_header[7:].strip()

    if not raw_token:
        return None

    try:
        user = resolve_user_from_token(raw_token, db)
    except HTTPException:
        return None

    if user.role not in allowed_roles:
        return None
    return user
