"""Authentication, password hashing, JWT tokens, and RBAC dependencies."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Callable

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import User
from .audit import record_audit

bearer_scheme = HTTPBearer(auto_error=False)

ROLE_LEVELS = {
    "viewer": 1,
    "operator": 2,
    "admin": 3,
}

DEFAULT_DEMO_PASSWORDS = ("admin123", "operator123", "viewer123")


def is_default_password(user: User) -> bool:
    """Return True if the user still uses one of the seeded demo passwords."""
    return any(verify_password(pwd, user.password_hash) for pwd in DEFAULT_DEMO_PASSWORDS)


def list_default_accounts_at_risk(db: Session) -> list[dict]:
    """Identify active accounts still relying on default initial passwords."""
    at_risk: list[dict] = []
    for u in db.query(User).filter(User.is_active.is_(True)).order_by(User.id.asc()).all():
        if is_default_password(u):
            at_risk.append({"username": u.username, "role": u.role})
    return at_risk


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_hex(16)
    iterations = 200_000
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash."""
    try:
        scheme, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        derived = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iter_str)
        )
        return hmac.compare_digest(derived.hex(), expected_hex)
    except Exception:
        return False


def create_access_token(user: User) -> str:
    """Create a signed JWT token embedding username and role."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.username,
        "role": user.role,
        "uid": user.id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expirée") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Jeton d'authentification invalide") from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentification requise")
    payload = decode_token(credentials.credentials)
    username = payload.get("sub")
    user = db.query(User).filter(User.username == username).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Utilisateur inactif ou introuvable")
    return user


def require_role(min_role: str) -> Callable[..., User]:
    """Dependency enforcing minimum RBAC role and logging denied attempts."""

    def dependency(
        request: Request,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        user_level = ROLE_LEVELS.get(user.role, 0)
        required_level = ROLE_LEVELS.get(min_role, 99)
        if user_level < required_level:
            client_ip = request.client.host if request.client else ""
            record_audit(
                db=db,
                username=user.username,
                role=user.role,
                action=f"ACCESS_DENIED:{request.method} {request.url.path}",
                target_type="rbac",
                target_id=min_role,
                status="denied",
                details=f"Rôle requis: {min_role}, rôle actuel: {user.role}",
                client_ip=client_ip,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission refusée : rôle '{min_role}' requis (votre rôle : '{user.role}')",
            )
        return user

    return dependency


def seed_default_users(db: Session) -> None:
    """Create default demo/admin accounts on first boot if DB has no users."""
    if db.query(User).count() > 0:
        return
    defaults = [
        User(
            username="admin",
            full_name="Administrateur KVM",
            role="admin",
            password_hash=hash_password("admin123"),
        ),
        User(
            username="operator",
            full_name="Opérateur Exploitation",
            role="operator",
            password_hash=hash_password("operator123"),
        ),
        User(
            username="viewer",
            full_name="Observateur Supervision",
            role="viewer",
            password_hash=hash_password("viewer123"),
        ),
    ]
    db.add_all(defaults)
    db.commit()
