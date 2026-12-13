"""Storage pools and volume management routes."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..auth import require_role
from ..database import get_db
from ..drivers.factory import get_driver
from ..models import User
from ..schemas import SensitiveConfirmRequest, StoragePoolOut, StorageVolumeOut, VolumeCreateRequest
from ..services.vm_service import verify_sensitive_confirmation

router = APIRouter(prefix="/api/v1/storage", tags=["Stockage KVM"])


@router.get("/pools", response_model=list[StoragePoolOut])
def list_pools(_: User = Depends(require_role("viewer"))):
    return get_driver().list_storage_pools()


@router.post("/pools/{pool_name}/volumes", response_model=StorageVolumeOut, status_code=status.HTTP_201_CREATED)
def create_volume(
    pool_name: str,
    payload: VolumeCreateRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    try:
        vol = get_driver().create_volume(pool_name, payload.name, payload.capacity_gb, payload.format)
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VOLUME_CREATE",
            target_type="volume",
            target_id=f"{pool_name}/{payload.name}",
            status="success",
            details=f"{payload.capacity_gb}GB ({payload.format})",
            client_ip=client_ip,
        )
        return vol
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VOLUME_CREATE",
            target_type="volume",
            target_id=f"{pool_name}/{payload.name}",
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


@router.post("/pools/{pool_name}/volumes/{vol_name}/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_volume(
    pool_name: str,
    vol_name: str,
    payload: SensitiveConfirmRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    verify_sensitive_confirmation(
        vol_name,
        payload.confirm_name,
        db=db,
        user=user,
        action="VOLUME_DELETE",
        target_type="volume",
        client_ip=client_ip,
    )
    try:
        get_driver().delete_volume(pool_name, vol_name)
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VOLUME_DELETE",
            target_type="volume",
            target_id=f"{pool_name}/{vol_name}",
            status="success",
            client_ip=client_ip,
        )
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VOLUME_DELETE",
            target_type="volume",
            target_id=f"{pool_name}/{vol_name}",
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise
