"""Business service for VM lifecycle, configuration persistence, and sensitive operation guards."""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..drivers.base import HypervisorDriver
from ..models import User, VMConfigRecord
from ..schemas import VMCreateRequest


def verify_sensitive_confirmation(expected_name: str, provided_name: str, *, db: Session, user: User, action: str, target_type: str, client_ip: str) -> None:
    """Enforce explicit resource name confirmation for destructive operations."""
    if expected_name != provided_name:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action=action,
            target_type=target_type,
            target_id=expected_name,
            status="denied",
            details=f"Confirmation invalide (reçu: '{provided_name}')",
            client_ip=client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Confirmation requise : saisissez exactement '{expected_name}' pour valider cette opération sensible.",
        )


def save_vm_config(db: Session, *, vm_data: dict, payload: VMCreateRequest, username: str) -> None:
    """Persist VM configuration and XML backup in SQLite."""
    existing = db.query(VMConfigRecord).filter(VMConfigRecord.vm_name == payload.name).first()
    if existing:
        existing.description = payload.description
        existing.vcpus = payload.vcpus
        existing.memory_mb = payload.memory_mb
        existing.disk_gb = payload.disk_gb
        existing.network_name = payload.network_name
        existing.iso_path = payload.iso_path
        existing.xml_backup = vm_data.get("xml", "")
    else:
        db.add(
            VMConfigRecord(
                vm_name=payload.name,
                description=payload.description,
                vcpus=payload.vcpus,
                memory_mb=payload.memory_mb,
                disk_gb=payload.disk_gb,
                network_name=payload.network_name,
                iso_path=payload.iso_path,
                xml_backup=vm_data.get("xml", ""),
                created_by=username,
            )
        )
    db.commit()


def backup_vm_xml(db: Session, driver: HypervisorDriver, vm_name: str) -> None:
    """Refresh stored XML backup for an existing VM."""
    try:
        vm = driver.get_vm(vm_name)
    except Exception:
        return
    record = db.query(VMConfigRecord).filter(VMConfigRecord.vm_name == vm_name).first()
    if record:
        record.xml_backup = vm.get("xml", "")
        record.vcpus = vm.get("vcpus", record.vcpus)
        record.memory_mb = vm.get("memory_mb", record.memory_mb)
        db.commit()
