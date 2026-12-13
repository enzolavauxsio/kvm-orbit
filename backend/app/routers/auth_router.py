"""Authentication and RBAC user management routes."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..auth import (
    create_access_token,
    get_current_user,
    hash_password,
    is_default_password,
    list_default_accounts_at_risk,
    require_role,
    verify_password,
)
from ..config import get_settings
from ..database import get_db
from ..models import User
from ..schemas import (
    ChangePasswordRequest,
    LoginRequest,
    SecurityStatusOut,
    TokenResponse,
    UserCreate,
    UserOut,
    UserRoleUpdate,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentification & Utilisateurs"])


def _serialize_user(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        using_default_password=is_default_password(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else ""
    user = db.query(User).filter(User.username == payload.username).first()
    if not user or not verify_password(payload.password, user.password_hash):
        record_audit(
            db=db,
            username=payload.username,
            role=user.role if user else "unknown",
            action="LOGIN",
            target_type="auth",
            target_id=payload.username,
            status="denied",
            details="Identifiants invalides",
            client_ip=client_ip,
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Identifiant ou mot de passe incorrect")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Compte désactivé")

    token = create_access_token(user)
    record_audit(
        db=db,
        username=user.username,
        role=user.role,
        action="LOGIN",
        target_type="auth",
        target_id=user.username,
        status="success",
        details="Connexion réussie",
        client_ip=client_ip,
    )
    return TokenResponse(access_token=token, user=_serialize_user(user))


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return _serialize_user(user)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    if not verify_password(payload.current_password, user.password_hash):
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="PASSWORD_CHANGE",
            target_type="auth",
            target_id=user.username,
            status="denied",
            details="Mot de passe actuel incorrect",
            client_ip=client_ip,
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mot de passe actuel incorrect")

    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le nouveau mot de passe doit être différent de l'actuel",
        )

    user.password_hash = hash_password(payload.new_password)
    db.commit()
    record_audit(
        db=db,
        username=user.username,
        role=user.role,
        action="PASSWORD_CHANGE",
        target_type="auth",
        target_id=user.username,
        status="success",
        details="Mot de passe mis à jour",
        client_ip=client_ip,
    )
    return {"message": "Mot de passe modifié avec succès", "using_default_password": False}


@router.get("/security-status", response_model=SecurityStatusOut)
def get_security_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    at_risk = list_default_accounts_at_risk(db) if user.role == "admin" else []
    return SecurityStatusOut(
        using_default_password=is_default_password(user),
        default_accounts_at_risk=at_risk,
        jwt_default_secret=settings.jwt_secret_key == "dev-secret-key-change-before-production",
    )


@router.get("/users", response_model=list[UserOut])
def list_users(_: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    users = db.query(User).order_by(User.id.asc()).all()
    return [_serialize_user(u) for u in users]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    if db.query(User).filter(User.username == payload.username).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"L'utilisateur '{payload.username}' existe déjà")

    user = User(
        username=payload.username,
        full_name=payload.full_name,
        role=payload.role,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="USER_CREATE",
        target_type="user",
        target_id=user.username,
        status="success",
        details=f"Rôle attribué: {user.role}",
        client_ip=client_ip,
    )
    return _serialize_user(user)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdate,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable")
    if user.id == admin.id and (payload.role != "admin" or not payload.is_active):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Impossible de rétrograder ou désactiver votre propre compte admin")

    user.role = payload.role
    user.is_active = payload.is_active
    db.commit()
    db.refresh(user)
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="USER_UPDATE",
        target_type="user",
        target_id=user.username,
        status="success",
        details=f"role={user.role}, active={user.is_active}",
        client_ip=client_ip,
    )
    return _serialize_user(user)
