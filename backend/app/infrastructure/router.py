"""Authenticated network and VM hardware controls for the infrastructure workspace."""
from datetime import datetime, timezone
import json
import uuid
from typing import Literal
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from ..audit import record_audit
from ..auth import require_role
from ..database import get_db
from ..drivers.factory import get_driver
from ..drivers.base import DriverError
from ..models import User
from .models import InfrastructureRecord
from .locking import mutation_lock
from .schemas import CheckpointAction, DiskGrow, DiskSpec, ForwardSpec, HostBridgeSpec, NetworkSpec, NICSpec, ProvisionSpec, Reservation
from .service import InfrastructureService, get_record, helper, host_interfaces, put_record

router = APIRouter(prefix="/api/v1/infrastructure", tags=["Infrastructure"])
viewer = require_role("viewer")
admin = require_role("admin")


def service(db):
    return InfrastructureService(get_driver(), db)


def change(db, user, request, resource, action, fn):
    with mutation_lock():
        job = {"id": uuid.uuid4().hex, "resource": resource, "action": action,
               "status": "running", "started": datetime.now(timezone.utc).isoformat(), "user": user.username}
        key = "job:" + job["id"]
        put_record(db, key, "job", job)
        try:
            result = fn()
            job["status"] = "completed"
            return {"operation": job["id"], "result": result}
        except Exception as exc:
            db.rollback()
            job["status"] = "failed"
            job["error"] = str(exc)[:500]
            if type(exc).__module__ == "libvirt":
                raise DriverError(str(exc)) from exc
            raise
        finally:
            job["finished"] = datetime.now(timezone.utc).isoformat()
            put_record(db, key, "job", job)
            record_audit(db=db, username=user.username, role=user.role, action=action,
                         target_type="infrastructure", target_id=resource, status="success" if job["status"] == "completed" else "error",
                         details=job.get("error", ""), client_ip=request.client.host if request.client else "")


@router.get("/inventory")
def inventory(db: Session = Depends(get_db), user: User = Depends(viewer)):
    svc = service(db)
    host = {"checkpoint": {"status": "none"}, "forwards": [], "available": True}
    try:
        host.update(helper("inventory"))
    except Exception as exc:
        host.update(available=False, error=str(exc))
    return {"networks": svc.networks(), "interfaces": host_interfaces(),
            "vms": svc.driver.list_vms(), "pools": svc.driver.list_storage_pools(), "host": host}


@router.get("/operations")
def operations(db: Session = Depends(get_db), user: User = Depends(viewer)):
    rows = db.query(InfrastructureRecord).filter_by(kind="job").order_by(InfrastructureRecord.updated_at.desc()).limit(50).all()
    return [json.loads(row.value_json) for row in rows]


@router.post("/networks")
def network_create(payload: NetworkSpec, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, payload.name, "NETWORK_CREATE", lambda: service(db).save_network(payload))


@router.put("/networks/{name}")
def network_update(name: str, payload: NetworkSpec, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "NETWORK_UPDATE", lambda: service(db).save_network(payload, existing=name))


@router.put("/networks/{name}/reservations")
def reservations(name: str, payload: list[Reservation], request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "DHCP_RESERVATIONS", lambda: service(db).set_reservations(name, payload))


@router.post("/networks/{name}/{action}")
def network_action(name: str, action: Literal["start", "stop", "delete"], request: Request,
                   db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "NETWORK_" + action.upper(), lambda: service(db).network_action(name, action))


@router.get("/vms/{name}/hardware")
def hardware(name: str, db: Session = Depends(get_db), user: User = Depends(viewer)):
    return service(db).hardware(name)


@router.post("/vms/{name}/disks")
def disk_attach(name: str, payload: DiskSpec, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "DISK_ATTACH", lambda: service(db).attach_disk(name, payload))


@router.patch("/vms/{name}/disks/{device}")
def disk_grow(name: str, device: str, payload: DiskGrow, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "DISK_EXPAND", lambda: service(db).grow_disk(name, device, payload.capacity_gb))


@router.delete("/vms/{name}/disks/{device}")
def disk_detach(name: str, device: str, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "DISK_DETACH", lambda: service(db).detach_disk(name, device))


@router.post("/vms/{name}/interfaces")
def nic_attach(name: str, payload: NICSpec, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "NIC_ATTACH", lambda: service(db).nic(name, payload))


@router.put("/vms/{name}/interfaces/{mac}")
def nic_update(name: str, mac: str, payload: NICSpec, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    mac = Reservation(mac=mac, ip="10.0.0.1").mac
    return change(db, user, request, name, "NIC_UPDATE", lambda: service(db).nic(name, payload, existing=mac))


@router.delete("/vms/{name}/interfaces/{mac}")
def nic_detach(name: str, mac: str, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "NIC_DETACH", lambda: service(db).detach_nic(name, mac))


@router.post("/vms/{name}/network-seed")
def seed(name: str, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "GUEST_NETWORK_SEED", lambda: service(db).seed_network(name))


@router.post("/vms/{name}/network-apply")
def guest_apply(name: str, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, name, "GUEST_NETWORK_APPLY", lambda: service(db).apply_guest_network(name))


@router.get("/vms/{name}/network-task")
def guest_status(name: str, db: Session = Depends(get_db), user: User = Depends(viewer)):
    return service(db).guest_task(name)


@router.post("/host/bridges")
def bridge_create(payload: HostBridgeSpec, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, payload.bridge, "HOST_BRIDGE_PREPARE", lambda: helper("bridge-apply", **payload.model_dump()))


@router.post("/host/bridges/{action}")
def bridge_action(action: Literal["confirm", "rollback"], payload: CheckpointAction, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, "host", "HOST_BRIDGE_" + action.upper(), lambda: helper("bridge-" + action, checkpoint=payload.checkpoint))


@router.post("/forwards")
def forward_create(payload: ForwardSpec, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, payload.network, "PORT_FORWARD_ADD", lambda: helper("forward-add", **payload.model_dump()))


@router.delete("/forwards/{rule_id}")
def forward_delete(rule_id: str, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    return change(db, user, request, rule_id, "PORT_FORWARD_DELETE", lambda: helper("forward-delete", id=rule_id))


@router.post("/vms/provision")
def provision(payload: ProvisionSpec, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    from ..routers.vm_router import provision_cloud_init_vm
    from ..models import VMConfigRecord
    from xml.etree import ElementTree as ET

    def execute():
        svc = service(db)
        deployment = payload.deployment.model_copy(deep=True)
        if not deployment.ci_password and not deployment.ci_ssh_key.strip():
            from ..drivers.base import DriverError
            raise DriverError("A password or SSH public key is required.")
        desired_start = deployment.auto_start_now
        deployment.auto_start_now = False
        deployment.network_name = payload.interfaces[0].network
        pool = svc.conn.storagePoolLookupByName(deployment.pool_name)
        from .storage_safety import assert_pool_mounted
        assert_pool_mounted(pool)
        if any(dom.name() == deployment.name for dom in svc.conn.listAllDomains()):
            from ..drivers.base import DriverError
            raise DriverError("A VM with that name already exists.")
        before = {vol.path() for current_pool in svc.conn.listAllStoragePools() if current_pool.isActive()
                  for vol in current_pool.listAllVolumes()}
        vm_uuid = None
        try:
            provision_cloud_init_vm(deployment, request, user, db)
            dom = svc.domain(deployment.name, stopped=True)
            vm_uuid = dom.UUIDString()
            primary_mac = ET.fromstring(dom.XMLDesc(2)).find("./devices/interface/mac").get("address")
            svc.nic(deployment.name, payload.interfaces[0], existing=primary_mac)
            for nic in payload.interfaces[1:]:
                svc.nic(deployment.name, nic)
            for disk in payload.disks:
                svc.attach_disk(deployment.name, disk)
            svc.seed_network(deployment.name)
            if desired_start:
                svc.driver.start_vm(deployment.name)
            return svc.hardware(deployment.name)
        except Exception:
            # Remove only resources created for this unique deployment.
            try:
                dom = svc.domain(deployment.name)
                if vm_uuid is None or dom.UUIDString() != vm_uuid:
                    raise RuntimeError("The deployment does not own this domain.")
                if dom.isActive():
                    dom.destroy()
                attached = [source.get("file") for source in ET.fromstring(dom.XMLDesc(2)).findall("./devices/disk/source")]
                dom.undefine()
                for path in attached:
                    if path not in before and path and Path(path).name.startswith(deployment.name):
                        try:
                            svc.conn.storageVolLookupByPath(path).delete(0)
                        except Exception:
                            pass
            except Exception:
                pass
            db.rollback()
            if vm_uuid:
                db.query(VMConfigRecord).filter_by(vm_name=deployment.name).delete()
            if vm_uuid:
                db.query(InfrastructureRecord).filter(InfrastructureRecord.key.in_(["address:" + vm_uuid, "guest-task:" + vm_uuid])).delete(synchronize_session=False)
            db.commit()
            raise
    from pathlib import Path
    return change(db, user, request, payload.deployment.name, "VM_PROVISION_HARDWARE", execute)
