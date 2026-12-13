"""Virtual Machine lifecycle and snapshot management endpoints."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..auth import require_role
from ..database import get_db
from ..drivers.factory import get_driver
from ..models import User, VMConfigRecord, VMTemplate
from ..schemas import (
    CloudInitProvisionRequest,
    GuestAgentInfoOut,
    GuestExecRequest,
    GuestExecResultOut,
    SensitiveConfirmRequest,
    SnapshotCreateRequest,
    SnapshotOut,
    VMCDROMUpdateRequest,
    VMCloneRequest,
    VMCreateRequest,
    VMDetailOut,
    VMDiskAttachRequest,
    VMInterfaceAttachRequest,
    VMResourcesUpdateRequest,
    VMSummaryOut,
)
from ..services.cloud_init import build_cloud_init_meta_data, build_cloud_init_user_data
from ..services.vm_service import backup_vm_xml, save_vm_config, verify_sensitive_confirmation

router = APIRouter(prefix="/api/v1/vms", tags=["Machines Virtuelles & Snapshots"])


def _enrich_vm_with_telemetry(vm: dict, request: Request) -> dict:
    telemetry = getattr(request.app.state, "telemetry", None)
    if telemetry is None:
        return vm
    latest = telemetry.get_latest_map().get("vms", {}).get(vm["name"])
    if latest:
        vm["cpu_percent"] = latest.get("cpu_percent", 0.0)
        vm["memory_percent"] = latest.get("memory_percent", 0.0)
    return vm


@router.get("", response_model=list[VMSummaryOut])
def list_vms(request: Request, _: User = Depends(require_role("viewer"))):
    vms = get_driver().list_vms()
    return [_enrich_vm_with_telemetry(vm, request) for vm in vms]


@router.get("/{vm_name}", response_model=VMDetailOut)
def get_vm(vm_name: str, request: Request, _: User = Depends(require_role("viewer"))):
    vm = get_driver().get_vm(vm_name)
    return _enrich_vm_with_telemetry(vm, request)


@router.post("", response_model=VMDetailOut, status_code=status.HTTP_201_CREATED)
def create_vm(
    payload: VMCreateRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    driver = get_driver()
    try:
        vm = driver.create_vm(
            name=payload.name,
            vcpus=payload.vcpus,
            memory_mb=payload.memory_mb,
            disk_gb=payload.disk_gb,
            pool_name=payload.pool_name,
            network_name=payload.network_name,
            iso_path=payload.iso_path,
            description=payload.description,
            autostart=payload.autostart,
            graphics_type=payload.graphics_type,
            keymap=payload.keymap,
        )
        save_vm_config(db, vm_data=vm, payload=payload, username=user.username)
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VM_CREATE",
            target_type="vm",
            target_id=payload.name,
            status="success",
            details=f"vcpus={payload.vcpus}, ram={payload.memory_mb}MB, disk={payload.disk_gb}GB, net={payload.network_name}",
            client_ip=client_ip,
        )
        return vm
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VM_CREATE",
            target_type="vm",
            target_id=payload.name,
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


@router.post("/provision", response_model=VMDetailOut, status_code=status.HTTP_201_CREATED)
def provision_cloud_init_vm(
    payload: CloudInitProvisionRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """Instantly provision a VM from a Cloud-Init template (base backing image + NoCloud cidata ISO)."""
    client_ip = request.client.host if request.client else ""
    tpl = db.query(VMTemplate).filter(VMTemplate.name == payload.template_name).first()
    if not tpl:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template Cloud-Init '{payload.template_name}' introuvable",
        )

    driver = get_driver()
    try:
        base_img = driver.ensure_base_image(payload.pool_name, tpl.base_image_volume, tpl.base_image_url)
        user_data = build_cloud_init_user_data(
            vm_name=payload.name,
            username=payload.ci_username,
            password=payload.ci_password,
            ssh_key=payload.ci_ssh_key,
            packages=payload.ci_packages,
            runcmd=payload.ci_runcmd,
            keymap=payload.keymap,
            os_family=tpl.os_family,
        )
        meta_data = build_cloud_init_meta_data(payload.name, str(int(datetime.now(timezone.utc).timestamp())))
        seed_iso = driver.create_cloud_init_iso(payload.pool_name, f"{payload.name}-cidata.iso", user_data, meta_data)

        vm = driver.create_vm(
            name=payload.name,
            vcpus=payload.vcpus,
            memory_mb=payload.memory_mb,
            disk_gb=payload.disk_gb,
            pool_name=payload.pool_name,
            network_name=payload.network_name,
            description=payload.description or f"Provisionné depuis {tpl.display_name}",
            autostart=payload.autostart,
            graphics_type=payload.graphics_type,
            keymap=payload.keymap,
            backing_image_path=base_img["path"],
            cloud_init_iso_path=seed_iso["path"],
        )
        if payload.auto_start_now:
            vm = driver.start_vm(payload.name)

        save_vm_config(
            db,
            vm_data=vm,
            payload=VMCreateRequest(
                name=payload.name,
                vcpus=payload.vcpus,
                memory_mb=payload.memory_mb,
                disk_gb=payload.disk_gb,
                pool_name=payload.pool_name,
                network_name=payload.network_name,
                description=vm.get("description", ""),
                autostart=payload.autostart,
                graphics_type=payload.graphics_type,
                keymap=payload.keymap,
            ),
            username=user.username,
        )
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VM_PROVISION_CLOUDINIT",
            target_type="vm",
            target_id=payload.name,
            status="success",
            details=f"template={tpl.name}, user={payload.ci_username}, started={payload.auto_start_now}",
            client_ip=client_ip,
        )
        return _enrich_vm_with_telemetry(vm, request)
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VM_PROVISION_CLOUDINIT",
            target_type="vm",
            target_id=payload.name,
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


def _run_vm_power_action(
    vm_name: str,
    action_name: str,
    fn,
    request: Request,
    user: User,
    db: Session,
) -> dict:
    client_ip = request.client.host if request.client else ""
    try:
        vm = fn(vm_name)
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action=action_name,
            target_type="vm",
            target_id=vm_name,
            status="success",
            details=f"Nouvel état: {vm.get('state')}",
            client_ip=client_ip,
        )
        return _enrich_vm_with_telemetry(vm, request)
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action=action_name,
            target_type="vm",
            target_id=vm_name,
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


@router.post("/{vm_name}/start", response_model=VMDetailOut)
def start_vm(
    vm_name: str,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    return _run_vm_power_action(vm_name, "VM_START", get_driver().start_vm, request, user, db)


@router.post("/{vm_name}/shutdown", response_model=VMDetailOut)
def shutdown_vm(
    vm_name: str,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    return _run_vm_power_action(vm_name, "VM_SHUTDOWN", get_driver().shutdown_vm, request, user, db)


@router.post("/{vm_name}/destroy", response_model=VMDetailOut)
def force_off_vm(
    vm_name: str,
    payload: SensitiveConfirmRequest,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    verify_sensitive_confirmation(
        vm_name, payload.confirm_name, db=db, user=user, action="VM_FORCE_OFF", target_type="vm", client_ip=client_ip
    )
    return _run_vm_power_action(vm_name, "VM_FORCE_OFF", get_driver().destroy_vm, request, user, db)


@router.post("/{vm_name}/reboot", response_model=VMDetailOut)
def reboot_vm(
    vm_name: str,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    return _run_vm_power_action(vm_name, "VM_REBOOT", get_driver().reboot_vm, request, user, db)


@router.post("/{vm_name}/suspend", response_model=VMDetailOut)
def suspend_vm(
    vm_name: str,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    return _run_vm_power_action(vm_name, "VM_SUSPEND", get_driver().suspend_vm, request, user, db)


@router.post("/{vm_name}/resume", response_model=VMDetailOut)
def resume_vm(
    vm_name: str,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    return _run_vm_power_action(vm_name, "VM_RESUME", get_driver().resume_vm, request, user, db)


@router.post("/{vm_name}/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_vm(
    vm_name: str,
    payload: SensitiveConfirmRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    verify_sensitive_confirmation(
        vm_name, payload.confirm_name, db=db, user=user, action="VM_DELETE", target_type="vm", client_ip=client_ip
    )
    try:
        get_driver().delete_vm(vm_name, delete_storage=payload.delete_storage)
        db.query(VMConfigRecord).filter(VMConfigRecord.vm_name == vm_name).delete()
        db.commit()
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VM_DELETE",
            target_type="vm",
            target_id=vm_name,
            status="success",
            details=f"delete_storage={payload.delete_storage}",
            client_ip=client_ip,
        )
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VM_DELETE",
            target_type="vm",
            target_id=vm_name,
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


# --- Snapshots ---

@router.get("/{vm_name}/snapshots", response_model=list[SnapshotOut])
def list_snapshots(vm_name: str, _: User = Depends(require_role("viewer"))):
    return get_driver().list_snapshots(vm_name)


@router.post("/{vm_name}/snapshots", response_model=SnapshotOut, status_code=status.HTTP_201_CREATED)
def create_snapshot(
    vm_name: str,
    payload: SnapshotCreateRequest,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    try:
        snap = get_driver().create_snapshot(
            vm_name,
            payload.name,
            payload.description,
            quiesce=payload.quiesce,
        )
        details_txt = f"quiesce={payload.quiesce} {payload.description}".strip()
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="SNAPSHOT_CREATE",
            target_type="snapshot",
            target_id=f"{vm_name}/{payload.name}",
            status="success",
            details=details_txt,
            client_ip=client_ip,
        )
        return snap
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="SNAPSHOT_CREATE",
            target_type="snapshot",
            target_id=f"{vm_name}/{payload.name}",
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


@router.post("/{vm_name}/snapshots/{snap_name}/revert", response_model=VMDetailOut)
def revert_snapshot(
    vm_name: str,
    snap_name: str,
    payload: SensitiveConfirmRequest,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    verify_sensitive_confirmation(
        snap_name,
        payload.confirm_name,
        db=db,
        user=user,
        action="SNAPSHOT_REVERT",
        target_type="snapshot",
        client_ip=client_ip,
    )
    try:
        vm = get_driver().revert_snapshot(vm_name, snap_name)
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="SNAPSHOT_REVERT",
            target_type="snapshot",
            target_id=f"{vm_name}/{snap_name}",
            status="success",
            details="Restauration effectuée",
            client_ip=client_ip,
        )
        return _enrich_vm_with_telemetry(vm, request)
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="SNAPSHOT_REVERT",
            target_type="snapshot",
            target_id=f"{vm_name}/{snap_name}",
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


@router.delete("/{vm_name}/snapshots/{snap_name}", status_code=status.HTTP_204_NO_CONTENT)
def delete_snapshot(
    vm_name: str,
    snap_name: str,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    try:
        get_driver().delete_snapshot(vm_name, snap_name)
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="SNAPSHOT_DELETE",
            target_type="snapshot",
            target_id=f"{vm_name}/{snap_name}",
            status="success",
            client_ip=client_ip,
        )
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="SNAPSHOT_DELETE",
            target_type="snapshot",
            target_id=f"{vm_name}/{snap_name}",
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


# --- QEMU Guest Agent (QGA) ---

@router.get("/{vm_name}/guest-agent", response_model=GuestAgentInfoOut)
def get_guest_agent_info(vm_name: str, _: User = Depends(require_role("viewer"))):
    return get_driver().get_guest_agent_info(vm_name)


@router.post("/{vm_name}/guest-agent/exec", response_model=GuestExecResultOut)
def exec_guest_agent_command(
    vm_name: str,
    payload: GuestExecRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    try:
        res = get_driver().guest_exec(
            vm_name,
            path="/bin/sh",
            args=["-c", payload.command],
            timeout_seconds=payload.timeout_seconds,
        )
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="GUEST_EXEC",
            target_type="vm",
            target_id=vm_name,
            status="success",
            details=f"cmd={payload.command[:180]} | rc={res['exit_code']}",
            client_ip=client_ip,
        )
        return res
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="GUEST_EXEC",
            target_type="vm",
            target_id=vm_name,
            status="error",
            details=f"cmd={payload.command[:120]} | {exc}",
            client_ip=client_ip,
        )
        raise


# --- Hardware Editing & Cloning ---

def _run_vm_mutation(
    *,
    vm_name: str,
    action: str,
    details: str,
    fn,
    request: Request,
    user: User,
    db: Session,
) -> dict:
    client_ip = request.client.host if request.client else ""
    try:
        vm = fn()
        backup_vm_xml(db, get_driver(), vm_name)
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action=action,
            target_type="vm",
            target_id=vm_name,
            status="success",
            details=details,
            client_ip=client_ip,
        )
        return _enrich_vm_with_telemetry(vm, request)
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action=action,
            target_type="vm",
            target_id=vm_name,
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


@router.patch("/{vm_name}/resources", response_model=VMDetailOut)
def update_vm_resources(
    vm_name: str,
    payload: VMResourcesUpdateRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    return _run_vm_mutation(
        vm_name=vm_name,
        action="VM_RESIZE",
        details=f"vcpus={payload.vcpus}, memory_mb={payload.memory_mb}, autostart={payload.autostart}",
        fn=lambda: get_driver().update_vm_resources(
            vm_name, vcpus=payload.vcpus, memory_mb=payload.memory_mb, autostart=payload.autostart
        ),
        request=request,
        user=user,
        db=db,
    )


@router.post("/{vm_name}/disks", response_model=VMDetailOut)
def attach_vm_disk(
    vm_name: str,
    payload: VMDiskAttachRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    return _run_vm_mutation(
        vm_name=vm_name,
        action="VM_DISK_ATTACH",
        details=f"pool={payload.pool_name}, vol={payload.vol_name or f'{payload.capacity_gb}GB'}, bus={payload.bus}",
        fn=lambda: get_driver().attach_disk(
            vm_name,
            pool_name=payload.pool_name,
            vol_name=payload.vol_name,
            capacity_gb=payload.capacity_gb,
            bus=payload.bus,
        ),
        request=request,
        user=user,
        db=db,
    )


@router.delete("/{vm_name}/disks/{device}", response_model=VMDetailOut)
def detach_vm_disk(
    vm_name: str,
    device: str,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    return _run_vm_mutation(
        vm_name=vm_name,
        action="VM_DISK_DETACH",
        details=f"device={device}",
        fn=lambda: get_driver().detach_disk(vm_name, device),
        request=request,
        user=user,
        db=db,
    )


@router.post("/{vm_name}/cdrom", response_model=VMDetailOut)
def update_vm_cdrom(
    vm_name: str,
    payload: VMCDROMUpdateRequest,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    return _run_vm_mutation(
        vm_name=vm_name,
        action="VM_CDROM_UPDATE",
        details=f"iso={payload.iso_path or '<eject>'}",
        fn=lambda: get_driver().set_cdrom(vm_name, payload.iso_path),
        request=request,
        user=user,
        db=db,
    )


@router.post("/{vm_name}/interfaces", response_model=VMDetailOut)
def attach_vm_interface(
    vm_name: str,
    payload: VMInterfaceAttachRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    return _run_vm_mutation(
        vm_name=vm_name,
        action="VM_NIC_ATTACH",
        details=f"network={payload.network_name}, model={payload.model}",
        fn=lambda: get_driver().attach_interface(vm_name, network_name=payload.network_name, model=payload.model),
        request=request,
        user=user,
        db=db,
    )


@router.delete("/{vm_name}/interfaces/{mac}", response_model=VMDetailOut)
def detach_vm_interface(
    vm_name: str,
    mac: str,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    return _run_vm_mutation(
        vm_name=vm_name,
        action="VM_NIC_DETACH",
        details=f"mac={mac}",
        fn=lambda: get_driver().detach_interface(vm_name, mac),
        request=request,
        user=user,
        db=db,
    )


@router.post("/{vm_name}/clone", response_model=VMDetailOut, status_code=status.HTTP_201_CREATED)
def clone_vm(
    vm_name: str,
    payload: VMCloneRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    try:
        cloned = get_driver().clone_vm(
            vm_name,
            new_name=payload.new_name,
            description=payload.description,
            linked_clone=payload.linked_clone,
        )
        save_vm_config(
            db,
            vm_data=cloned,
            payload=VMCreateRequest(
                name=payload.new_name,
                vcpus=cloned["vcpus"],
                memory_mb=cloned["memory_mb"],
                disk_gb=10,
                network_name=(cloned["networks"][0] if cloned.get("networks") else "default"),
                description=cloned.get("description", ""),
                autostart=cloned.get("autostart", False),
            ),
            username=user.username,
        )
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VM_CLONE",
            target_type="vm",
            target_id=payload.new_name,
            status="success",
            details=f"source={vm_name}, linked={payload.linked_clone}",
            client_ip=client_ip,
        )
        return _enrich_vm_with_telemetry(cloned, request)
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="VM_CLONE",
            target_type="vm",
            target_id=payload.new_name,
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise
