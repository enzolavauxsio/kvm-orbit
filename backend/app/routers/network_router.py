"""Virtual network management routes."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..auth import require_role
from ..database import get_db
from ..drivers.factory import get_driver
from ..models import User
from ..schemas import NetworkCreateRequest, NetworkOut, NetworkTopologyOut, SensitiveConfirmRequest
from ..services.vm_service import verify_sensitive_confirmation

router = APIRouter(prefix="/api/v1/networks", tags=["Réseaux Virtuels"])


@router.get("", response_model=list[NetworkOut])
def list_networks(_: User = Depends(require_role("viewer"))):
    return get_driver().list_networks()


@router.get("/topology", response_model=NetworkTopologyOut)
def get_network_topology(request: Request, _: User = Depends(require_role("viewer"))):
    """Return a graph snapshot (host, networks, VMs, links, telemetry, forwards)."""
    driver = get_driver()
    host_info = driver.get_host_info()
    raw_networks = driver.list_networks()
    raw_vms = driver.list_vms()

    telemetry_svc = getattr(request.app.state, "telemetry", None)
    latest = telemetry_svc.get_latest_map() if telemetry_svc is not None else {"host": None, "vms": {}}
    host_live = latest.get("host") or {}
    vms_live = latest.get("vms") or {}

    lease_by_mac: dict[str, str] = {}
    net_map: dict[str, dict] = {}
    for net in raw_networks:
        for lease in net.get("leases", []):
            mac = str(lease.get("mac", "")).lower()
            ip = lease.get("ip_address")
            if mac and ip:
                lease_by_mac[mac] = ip
        net_map[net["name"]] = {
            "name": net["name"],
            "uuid": net.get("uuid", ""),
            "active": bool(net.get("active", True)),
            "autostart": bool(net.get("autostart", False)),
            "bridge": net.get("bridge", ""),
            "forward_mode": net.get("forward_mode", "nat"),
            "cidr": net.get("cidr", ""),
            "dhcp_start": net.get("dhcp_start", ""),
            "dhcp_end": net.get("dhcp_end", ""),
            "leases": net.get("leases", []),
            "vm_count": 0,
            "synthetic": False,
        }

    vm_nodes: list[dict] = []
    links: list[dict] = []

    for vm_summary in raw_vms:
        vm_name = vm_summary["name"]
        try:
            detail = driver.get_vm(vm_name)
        except Exception:
            detail = {**vm_summary, "interfaces": []}

        live = vms_live.get(vm_name) or {}
        net_rx = float(live.get("net_rx_kbps", 0.0))
        net_tx = float(live.get("net_tx_kbps", 0.0))

        enriched_ifaces: list[dict] = []
        seen_nets_for_vm: set[str] = set()
        for idx, iface in enumerate(detail.get("interfaces", [])):
            net_name = iface.get("network") or "default"
            mac = iface.get("mac", "")
            ip = iface.get("ip_address") or lease_by_mac.get(mac.lower())
            enriched_ifaces.append(
                {
                    "mac": mac,
                    "network": net_name,
                    "model": iface.get("model", "virtio"),
                    "ip_address": ip,
                }
            )
            if net_name not in net_map:
                net_map[net_name] = {
                    "name": net_name,
                    "uuid": "",
                    "active": True,
                    "autostart": False,
                    "bridge": net_name,
                    "forward_mode": "bridge",
                    "cidr": "",
                    "dhcp_start": "",
                    "dhcp_end": "",
                    "leases": [],
                    "vm_count": 0,
                    "synthetic": True,
                }
            if net_name not in seen_nets_for_vm:
                net_map[net_name]["vm_count"] += 1
                seen_nets_for_vm.add(net_name)

            links.append(
                {
                    "id": f"{net_name}->{vm_name}:{mac or idx}",
                    "source_type": "network",
                    "source_id": net_name,
                    "target_type": "vm",
                    "target_id": vm_name,
                    "label": ip or mac or net_name,
                    "mac": mac,
                    "ip_address": ip,
                    "model": iface.get("model", "virtio"),
                    "active": detail.get("state") == "running" and bool(net_map[net_name]["active"]),
                    "net_rx_kbps": net_rx,
                    "net_tx_kbps": net_tx,
                }
            )

        vm_nodes.append(
            {
                "name": vm_name,
                "uuid": detail.get("uuid", vm_summary.get("uuid", "")),
                "state": detail.get("state", vm_summary.get("state", "unknown")),
                "vcpus": detail.get("vcpus", vm_summary.get("vcpus", 1)),
                "memory_mb": detail.get("memory_mb", vm_summary.get("memory_mb", 512)),
                "autostart": bool(detail.get("autostart", vm_summary.get("autostart", False))),
                "cpu_percent": float(live.get("cpu_percent", detail.get("cpu_percent", 0.0))),
                "memory_percent": float(live.get("memory_percent", detail.get("memory_percent", 0.0))),
                "net_rx_kbps": net_rx,
                "net_tx_kbps": net_tx,
                "disk_read_kbps": float(live.get("disk_read_kbps", 0.0)),
                "disk_write_kbps": float(live.get("disk_write_kbps", 0.0)),
                "vnc_port": detail.get("vnc_port"),
                "spice_port": detail.get("spice_port"),
                "interfaces": enriched_ifaces,
            }
        )

    host_links = [
        {
            "id": f"host->{net['name']}",
            "source_type": "host",
            "source_id": host_info["hostname"],
            "target_type": "network",
            "target_id": net["name"],
            "label": net["bridge"] or net["forward_mode"],
            "mac": "",
            "ip_address": None,
            "model": net["forward_mode"],
            "active": bool(net["active"]),
            "net_rx_kbps": 0.0,
            "net_tx_kbps": 0.0,
        }
        for net in net_map.values()
    ]

    forwards: list[dict] = []
    if getattr(driver, "driver_mode", "") == "libvirt":
        try:
            from ..infrastructure.service import helper

            inv = helper("inventory")
            for f in inv.get("forwards", []):
                forwards.append(
                    {
                        "id": str(f.get("id", "")),
                        "network": str(f.get("network", "")),
                        "ingress": str(f.get("ingress", "")),
                        "protocol": str(f.get("protocol", "tcp")),
                        "host_port": int(f["host_port"]),
                        "target_ip": str(f["target_ip"]),
                        "guest_port": int(f["guest_port"]),
                    }
                )
        except Exception:
            forwards = []

    host_out = {
        "hostname": host_info["hostname"],
        "driver_mode": host_info.get("driver_mode", driver.driver_mode),
        "hypervisor_version": host_info.get("hypervisor_version", ""),
        "cpu_cores": int(host_info.get("cpu_cores", 0)),
        "memory_total_mb": int(host_info.get("memory_total_mb", 0)),
        "memory_free_mb": int(host_info.get("memory_free_mb", 0)),
        "cpu_percent": float(host_live.get("cpu_percent", 0.0)),
        "memory_percent": float(host_live.get("memory_percent", 0.0)),
        "connected": bool(host_info.get("connected", True)),
        "active_vms": int(host_info.get("active_vms", 0)),
        "total_vms": int(host_info.get("total_vms", len(vm_nodes))),
    }

    return NetworkTopologyOut(
        host=host_out,
        networks=list(net_map.values()),
        vms=vm_nodes,
        links=host_links + links,
        forwards=forwards,
    )


@router.post("", response_model=NetworkOut, status_code=status.HTTP_201_CREATED)
def create_network(
    payload: NetworkCreateRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    try:
        net = get_driver().create_network(
            name=payload.name,
            forward_mode=payload.forward_mode,
            bridge_name=payload.bridge_name,
            subnet_ip=payload.subnet_ip,
            netmask=payload.netmask,
            dhcp_start=payload.dhcp_start,
            dhcp_end=payload.dhcp_end,
            autostart=payload.autostart,
        )
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="NETWORK_CREATE",
            target_type="network",
            target_id=payload.name,
            status="success",
            details=f"mode={payload.forward_mode}, subnet={payload.subnet_ip}",
            client_ip=client_ip,
        )
        return net
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="NETWORK_CREATE",
            target_type="network",
            target_id=payload.name,
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


@router.post("/{network_name}/start", response_model=NetworkOut)
def start_network(
    network_name: str,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    net = get_driver().start_network(network_name)
    record_audit(
        db=db,
        username=user.username,
        role=user.role,
        action="NETWORK_START",
        target_type="network",
        target_id=network_name,
        status="success",
        client_ip=client_ip,
    )
    return net


@router.post("/{network_name}/stop", response_model=NetworkOut)
def stop_network(
    network_name: str,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    net = get_driver().stop_network(network_name)
    record_audit(
        db=db,
        username=user.username,
        role=user.role,
        action="NETWORK_STOP",
        target_type="network",
        target_id=network_name,
        status="success",
        client_ip=client_ip,
    )
    return net


@router.post("/{network_name}/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_network(
    network_name: str,
    payload: SensitiveConfirmRequest,
    request: Request,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    verify_sensitive_confirmation(
        network_name,
        payload.confirm_name,
        db=db,
        user=user,
        action="NETWORK_DELETE",
        target_type="network",
        client_ip=client_ip,
    )
    try:
        get_driver().delete_network(network_name)
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="NETWORK_DELETE",
            target_type="network",
            target_id=network_name,
            status="success",
            client_ip=client_ip,
        )
    except Exception as exc:
        record_audit(
            db=db,
            username=user.username,
            role=user.role,
            action="NETWORK_DELETE",
            target_type="network",
            target_id=network_name,
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise
