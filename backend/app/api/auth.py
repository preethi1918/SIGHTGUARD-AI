"""Authentication, registration, logout revocation, and admin role management routes."""

from datetime import datetime, timezone
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas import (
    AuthLoginRequest,
    AuthRegisterRequest,
    TokenResponse,
    UserOut,
    UserRoleUpdateRequest,
    UserStatusUpdateRequest,
)
from app.core.security import (
    ADMIN_ROLES,
    create_access_token,
    get_current_token_payload,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from app.database.models import RevokedToken, User
from app.database.session import get_db
from app.services.audit_service import audit_service

router = APIRouter(prefix="/api/auth", tags=["Authentication & RBAC"])


@router.get("/bootstrap-status")
def get_bootstrap_status(db: Session = Depends(get_db)) -> Dict[str, bool]:
    """Report whether an initial password-enabled user has been registered."""
    count = db.scalar(select(func.count(User.id)).where(User.password_hash.is_not(None)))
    return {"has_registered_users": int(count or 0) > 0}


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(payload: AuthRegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Register a new account; first bootstrapped account may choose admin role."""
    existing = db.scalar(select(User).where(User.username == payload.username))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Username is already taken.")

    password_users_count = int(
        db.scalar(select(func.count(User.id)).where(User.password_hash.is_not(None))) or 0
    )
    if password_users_count == 0:
        assigned_role = payload.role or "administrator"
    else:
        # Prevent privilege escalation on public self-registration after initial bootstrap
        assigned_role = "viewer"

    user = User(
        username=payload.username,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        role=assigned_role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    audit_service.log_action(
        db,
        category="auth",
        action="user_registered",
        actor_user_id=user.id,
        actor_username=user.username,
        resource_type="user",
        resource_id=str(user.id),
        details={"role": assigned_role},
    )

    token, _jti, exp_dt = create_access_token(user.id, user.username, user.role)
    return TokenResponse(
        access_token=token,
        expires_at=exp_dt,
        user=UserOut.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login_user(payload: AuthLoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate credentials and issue an HS256 JWT access token."""
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled.",
        )

    token, _jti, exp_dt = create_access_token(user.id, user.username, user.role)
    audit_service.log_action(
        db,
        category="auth",
        action="user_logged_in",
        actor_user_id=user.id,
        actor_username=user.username,
        resource_type="user",
        resource_id=str(user.id),
    )
    return TokenResponse(
        access_token=token,
        expires_at=exp_dt,
        user=UserOut.model_validate(user),
    )


@router.post("/logout")
def logout_user(
    token_payload: Dict = Depends(get_current_token_payload),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    """Revoke current access token JTI on logout."""
    jti = str(token_payload["jti"])
    if db.scalar(select(RevokedToken).where(RevokedToken.jti == jti)) is None:
        exp_dt = datetime.fromtimestamp(int(token_payload["exp"]), tz=timezone.utc)
        db.add(RevokedToken(jti=jti, expires_at=exp_dt))
        db.commit()
    audit_service.log_action(
        db,
        category="auth",
        action="user_logged_out",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="user",
        resource_id=str(current_user.id),
    )
    return {"status": "logged_out", "username": current_user.username}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return currently authenticated user profile."""
    return UserOut.model_validate(current_user)


@router.get("/users", response_model=List[UserOut])
def list_users(
    _admin: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> List[UserOut]:
    """List user accounts (Administrator only)."""
    rows = db.scalars(select(User).order_by(User.id)).all()
    return [UserOut.model_validate(r) for r in rows]


@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdateRequest,
    admin: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserOut:
    """Assign RBAC role to a user account (Administrator only)."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    prev_role = user.role
    user.role = payload.role
    db.commit()
    db.refresh(user)
    audit_service.log_action(
        db,
        category="auth",
        action="user_role_updated",
        actor_user_id=admin.id,
        actor_username=admin.username,
        resource_type="user",
        resource_id=str(user.id),
        details={"target_username": user.username, "previous_role": prev_role, "role": payload.role},
    )
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}/status", response_model=UserOut)
def update_user_status(
    user_id: int,
    payload: UserStatusUpdateRequest,
    admin: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserOut:
    """Activate or deactivate a user account (Administrator only)."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == admin.id and not payload.is_active:
        raise HTTPException(status_code=400, detail="Administrators cannot disable themselves.")
    user.is_active = payload.is_active
    db.commit()
    db.refresh(user)
    audit_service.log_action(
        db,
        category="auth",
        action="user_status_updated",
        actor_user_id=admin.id,
        actor_username=admin.username,
        resource_type="user",
        resource_id=str(user.id),
        details={"target_username": user.username, "is_active": payload.is_active},
    )
    return UserOut.model_validate(user)
