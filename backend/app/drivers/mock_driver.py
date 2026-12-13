"""Stateful in-memory KVM hypervisor simulator for automated tests and offline development."""

from copy import deepcopy
from datetime import datetime, timezone
import random
import uuid

from .base import (
    DriverError,
    HypervisorDriver,
    InvalidStateTransitionError,
    RawHostCounters,
    RawVMCounters,
    ResourceAlreadyExistsError,
    ResourceNotFoundError,
)
from .qga_helpers import build_unavailable_guest_info
from .xml_builder import (
    add_disk_to_domain_xml,
    add_interface_to_domain_xml,
    build_cloned_domain_xml,
    build_domain_xml,
    next_free_disk_device,
    remove_disk_from_domain_xml,
    remove_interface_from_domain_xml,
    set_cdrom_in_domain_xml,
    update_domain_resources_xml,
)


class MockKVMDriver(HypervisorDriver):
    """Simulates a realistic KVM/libvirt host in memory."""

    driver_mode = "mock"

    def __init__(self) -> None:
        self._tick = 0
        self._pools: dict[str, dict] = {
            "default": {
                "name": "default",
                "state": "running",
                "autostart": True,
                "path": "/var/lib/libvirt/images",
                "capacity_gb": 120.0,
                "volumes": {
                    "ubuntu-app-01.qcow2": {
                        "name": "ubuntu-app-01.qcow2",
                        "path": "/var/lib/libvirt/images/ubuntu-app-01.qcow2",
                        "format": "qcow2",
                        "capacity_gb": 25.0,
                        "allocation_gb": 8.4,
                    },
                    "debian-db-01.qcow2": {
                        "name": "debian-db-01.qcow2",
                        "path": "/var/lib/libvirt/images/debian-db-01.qcow2",
                        "format": "qcow2",
                        "capacity_gb": 40.0,
                        "allocation_gb": 12.1,
                    },
                },
            }
        }
        self._networks: dict[str, dict] = {
            "default": {
                "name": "default",
                "uuid": str(uuid.uuid4()),
                "active": True,
                "autostart": True,
                "persistent": True,
                "bridge": "virbr0",
                "forward_mode": "nat",
                "cidr": "192.168.122.1 (255.255.255.0)",
                "dhcp_start": "192.168.122.2",
                "dhcp_end": "192.168.122.254",
                "leases": [
                    {
                        "mac": "52:54:00:aa:bb:01",
                        "ip_address": "192.168.122.42",
                        "hostname": "ubuntu-app-01",
                        "expiry_time": "2026-12-01 12:00:00",
                    }
                ],
            }
        }
        self._vms: dict[str, dict] = {
            "ubuntu-app-01": {
                "name": "ubuntu-app-01",
                "uuid": str(uuid.uuid4()),
                "state": "running",
                "vcpus": 2,
                "memory_mb": 2048,
                "autostart": True,
                "os_type": "hvm",
                "architecture": "x86_64",
                "description": "Serveur applicatif Ubuntu (simulation)",
                "disks": [
                    {
                        "device": "vda",
                        "source": "/var/lib/libvirt/images/ubuntu-app-01.qcow2",
                        "format": "qcow2",
                        "bus": "virtio",
                    }
                ],
                "interfaces": [
                    {
                        "mac": "52:54:00:aa:bb:01",
                        "network": "default",
                        "model": "virtio",
                        "ip_address": "192.168.122.42",
                    }
                ],
                "vnc_port": 5900,
                "xml": build_domain_xml(
                    name="ubuntu-app-01",
                    vcpus=2,
                    memory_mb=2048,
                    disk_path="/var/lib/libvirt/images/ubuntu-app-01.qcow2",
                    network_name="default",
                    description="Serveur applicatif Ubuntu (simulation)",
                ),
                "snapshots": [
                    {
                        "name": "initial-clean",
                        "state": "running",
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "description": "État initial après provisioning",
                        "is_current": True,
                    }
                ],
                "_counters": {"cpu_ns": 10_000_000_000, "rd": 1_000_000, "wr": 500_000, "rx": 2_000_000, "tx": 800_000},
            },
            "debian-db-01": {
                "name": "debian-db-01",
                "uuid": str(uuid.uuid4()),
                "state": "shutoff",
                "vcpus": 4,
                "memory_mb": 4096,
                "autostart": False,
                "os_type": "hvm",
                "architecture": "x86_64",
                "description": "Base de données PostgreSQL",
                "disks": [
                    {
                        "device": "vda",
                        "source": "/var/lib/libvirt/images/debian-db-01.qcow2",
                        "format": "qcow2",
                        "bus": "virtio",
                    }
                ],
                "interfaces": [
                    {
                        "mac": "52:54:00:aa:bb:02",
                        "network": "default",
                        "model": "virtio",
                        "ip_address": None,
                    }
                ],
                "vnc_port": None,
                "xml": build_domain_xml(
                    name="debian-db-01",
                    vcpus=4,
                    memory_mb=4096,
                    disk_path="/var/lib/libvirt/images/debian-db-01.qcow2",
                    network_name="default",
                    description="Base de données PostgreSQL",
                ),
                "snapshots": [],
                "_counters": {"cpu_ns": 0, "rd": 0, "wr": 0, "rx": 0, "tx": 0},
            },
        }

    def get_host_info(self) -> dict:
        running = sum(1 for vm in self._vms.values() if vm["state"] == "running")
        used_mb = sum(vm["memory_mb"] for vm in self._vms.values() if vm["state"] == "running") + 1024
        return {
            "hostname": "kvm-node-mock",
            "driver_mode": self.driver_mode,
            "libvirt_uri": "mock:///system",
            "hypervisor_version": "QEMU/KVM 8.2.2 (Simulateur)",
            "architecture": "x86_64",
            "cpu_model": "AMD EPYC / Intel Xeon (Mock KVM)",
            "cpu_cores": 8,
            "memory_total_mb": 16384,
            "memory_free_mb": max(512, 16384 - used_mb),
            "uptime_seconds": 86400 + self._tick * 5,
            "connected": True,
            "active_vms": running,
            "total_vms": len(self._vms),
        }

    def _vm_summary(self, vm: dict) -> dict:
        return {
            "name": vm["name"],
            "uuid": vm["uuid"],
            "state": vm["state"],
            "vcpus": vm["vcpus"],
            "memory_mb": vm["memory_mb"],
            "autostart": vm["autostart"],
            "cpu_percent": 0.0,
            "memory_percent": 0.0,
            "networks": [i["network"] for i in vm["interfaces"]],
        }

    def list_vms(self) -> list[dict]:
        return [self._vm_summary(vm) for vm in self._vms.values()]

    def get_vm(self, name: str) -> dict:
        if name not in self._vms:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.")
        vm = deepcopy(self._vms[name])
        vm.pop("snapshots", None)
        vm.pop("_counters", None)
        vm["cpu_percent"] = 0.0
        vm["memory_percent"] = 0.0
        vm["networks"] = [i["network"] for i in vm["interfaces"]]
        return vm

    def create_vm(
        self,
        *,
        name: str,
        vcpus: int,
        memory_mb: int,
        disk_gb: int,
        pool_name: str,
        network_name: str,
        iso_path: str = "",
        description: str = "",
        autostart: bool = False,
        graphics_type: str = "both",
        keymap: str = "fr",
        backing_image_path: str = "",
        cloud_init_iso_path: str = "",
    ) -> dict:
        if name in self._vms:
            raise ResourceAlreadyExistsError(f"La VM '{name}' existe déjà.")
        if pool_name not in self._pools:
            raise ResourceNotFoundError(f"Pool de stockage '{pool_name}' introuvable.")
        if network_name not in self._networks:
            raise ResourceNotFoundError(f"Réseau '{network_name}' introuvable.")

        vol = self.create_volume(pool_name, f"{name}.qcow2", disk_gb, "qcow2")
        mac = "52:54:00:" + ":".join(f"{random.randint(0, 255):02x}" for _ in range(3))
        xml_str = build_domain_xml(
            name=name,
            vcpus=vcpus,
            memory_mb=memory_mb,
            disk_path=vol["path"],
            network_name=network_name,
            iso_path=iso_path,
            description=description,
        )
        self._vms[name] = {
            "name": name,
            "uuid": str(uuid.uuid4()),
            "state": "shutoff",
            "vcpus": vcpus,
            "memory_mb": memory_mb,
            "autostart": autostart,
            "os_type": "hvm",
            "architecture": "x86_64",
            "description": description,
            "disks": [
                {"device": "vda", "device_type": "disk", "source": vol["path"], "format": "qcow2", "bus": "virtio"},
                *(
                    [{"device": "sdb", "device_type": "cdrom", "source": cloud_init_iso_path, "format": "raw", "bus": "sata"}]
                    if cloud_init_iso_path
                    else []
                ),
            ],
            "interfaces": [{"mac": mac, "network": network_name, "model": "virtio", "ip_address": None}],
            "vnc_port": None,
            "spice_port": None,
            "xml": build_domain_xml(
                name=name,
                vcpus=vcpus,
                memory_mb=memory_mb,
                disk_path=vol["path"],
                network_name=network_name,
                iso_path=iso_path,
                description=description,
                graphics_type=graphics_type,
                keymap=keymap,
                cloud_init_iso_path=cloud_init_iso_path,
            ),
            "snapshots": [],
            "_counters": {"cpu_ns": 0, "rd": 0, "wr": 0, "rx": 0, "tx": 0},
        }
        return self.get_vm(name)

    def start_vm(self, name: str) -> dict:
        vm = self._vms.get(name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.")
        if vm["state"] == "running":
            raise InvalidStateTransitionError(f"La VM '{name}' est déjà démarrée.")
        vm["state"] = "running"
        vm["vnc_port"] = 5901
        return self.get_vm(name)

    def shutdown_vm(self, name: str) -> dict:
        vm = self._vms.get(name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.")
        if vm["state"] == "shutoff":
            raise InvalidStateTransitionError(f"La VM '{name}' est déjà arrêtée.")
        vm["state"] = "shutoff"
        vm["vnc_port"] = None
        return self.get_vm(name)

    def destroy_vm(self, name: str) -> dict:
        return self.shutdown_vm(name)

    def reboot_vm(self, name: str) -> dict:
        vm = self._vms.get(name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.")
        if vm["state"] != "running":
            raise InvalidStateTransitionError(f"La VM '{name}' doit être démarrée pour redémarrer.")
        return self.get_vm(name)

    def suspend_vm(self, name: str) -> dict:
        vm = self._vms.get(name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.")
        if vm["state"] != "running":
            raise InvalidStateTransitionError(f"La VM '{name}' doit être en cours d'exécution pour être mise en pause.")
        vm["state"] = "paused"
        return self.get_vm(name)

    def resume_vm(self, name: str) -> dict:
        vm = self._vms.get(name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.")
        if vm["state"] != "paused":
            raise InvalidStateTransitionError(f"La VM '{name}' n'est pas en pause.")
        vm["state"] = "running"
        return self.get_vm(name)

    def delete_vm(self, name: str, *, delete_storage: bool = False) -> None:
        vm = self._vms.get(name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.")
        if delete_storage:
            for disk in vm["disks"]:
                for pool in self._pools.values():
                    for vname, vol in list(pool["volumes"].items()):
                        if vol["path"] == disk["source"]:
                            del pool["volumes"][vname]
        del self._vms[name]

    def _require_shutoff_mock(self, name: str) -> dict:
        vm = self._vms.get(name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.")
        if vm["state"] != "shutoff":
            raise InvalidStateTransitionError(
                f"La VM '{name}' doit être arrêtée (shutoff) pour modifier son matériel ou la cloner."
            )
        return vm

    def update_vm_resources(
        self, name: str, *, vcpus: int | None = None, memory_mb: int | None = None, autostart: bool | None = None
    ) -> dict:
        vm = self._vms.get(name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.")
        if vcpus is not None or memory_mb is not None:
            if vm["state"] != "shutoff":
                raise InvalidStateTransitionError(
                    f"Arrêtez la VM '{name}' avant de modifier ses vCPU ou sa RAM."
                )
            if vcpus is not None:
                vm["vcpus"] = vcpus
            if memory_mb is not None:
                vm["memory_mb"] = memory_mb
            vm["xml"] = update_domain_resources_xml(vm["xml"], vcpus=vcpus, memory_mb=memory_mb)
        if autostart is not None:
            vm["autostart"] = autostart
        return self.get_vm(name)

    def attach_disk(
        self, name: str, *, pool_name: str, vol_name: str = "", capacity_gb: int = 10, bus: str = "virtio"
    ) -> dict:
        vm = self._require_shutoff_mock(name)
        pool = self._pools.get(pool_name)
        if not pool:
            raise ResourceNotFoundError(f"Pool '{pool_name}' introuvable.")
        device = next_free_disk_device([d["device"] for d in vm["disks"]], bus=bus)
        if vol_name.strip():
            vol = pool["volumes"].get(vol_name.strip())
            if not vol:
                raise ResourceNotFoundError(f"Volume '{vol_name}' introuvable dans '{pool_name}'.")
        else:
            vol = self.create_volume(pool_name, f"{name}-{device}.qcow2", capacity_gb, "qcow2")
        vm["disks"].append(
            {"device": device, "device_type": "disk", "source": vol["path"], "format": vol["format"], "bus": bus}
        )
        vm["xml"] = add_disk_to_domain_xml(vm["xml"], disk_path=vol["path"], device=device, fmt=vol["format"], bus=bus)
        return self.get_vm(name)

    def detach_disk(self, name: str, device: str) -> dict:
        vm = self._require_shutoff_mock(name)
        if device == "vda":
            raise InvalidStateTransitionError("Impossible de détacher le disque système principal (vda).")
        before = len(vm["disks"])
        vm["disks"] = [d for d in vm["disks"] if not (d["device"] == device and d.get("device_type", "disk") == "disk")]
        if len(vm["disks"]) == before:
            raise ResourceNotFoundError(f"Disque '{device}' introuvable sur '{name}'.")
        vm["xml"] = remove_disk_from_domain_xml(vm["xml"], device)
        return self.get_vm(name)

    def set_cdrom(self, name: str, iso_path: str) -> dict:
        vm = self._require_shutoff_mock(name)
        clean_iso = iso_path.strip()
        cdrom = next((d for d in vm["disks"] if d.get("device_type") == "cdrom" or d["device"] == "sda"), None)
        if cdrom:
            cdrom["source"] = clean_iso
        elif clean_iso:
            vm["disks"].append(
                {"device": "sda", "device_type": "cdrom", "source": clean_iso, "format": "raw", "bus": "sata"}
            )
        vm["xml"] = set_cdrom_in_domain_xml(vm["xml"], clean_iso)
        return self.get_vm(name)

    def attach_interface(self, name: str, *, network_name: str, model: str = "virtio") -> dict:
        vm = self._require_shutoff_mock(name)
        if network_name not in self._networks:
            raise ResourceNotFoundError(f"Réseau '{network_name}' introuvable.")
        mac = "52:54:00:" + ":".join(f"{random.randint(0, 255):02x}" for _ in range(3))
        vm["interfaces"].append({"mac": mac, "network": network_name, "model": model, "ip_address": None})
        vm["xml"] = add_interface_to_domain_xml(vm["xml"], network_name=network_name, model=model)
        return self.get_vm(name)

    def detach_interface(self, name: str, mac: str) -> dict:
        vm = self._require_shutoff_mock(name)
        target = mac.lower().strip()
        before = len(vm["interfaces"])
        vm["interfaces"] = [i for i in vm["interfaces"] if i["mac"].lower() != target]
        if len(vm["interfaces"]) == before:
            raise ResourceNotFoundError(f"Interface '{mac}' introuvable sur '{name}'.")
        vm["xml"] = remove_interface_from_domain_xml(vm["xml"], mac)
        return self.get_vm(name)

    def clone_vm(self, name: str, *, new_name: str, description: str = "", linked_clone: bool = True) -> dict:
        if new_name in self._vms:
            raise ResourceAlreadyExistsError(f"La VM '{new_name}' existe déjà.")
        src = self._require_shutoff_mock(name)
        cloned = deepcopy(src)
        cloned["name"] = new_name
        cloned["uuid"] = str(uuid.uuid4())
        cloned["description"] = description or f"Clone de {name}"
        cloned["snapshots"] = []

        disk_map: dict[str, str] = {}
        new_disks = []
        idx = 0
        for disk in cloned["disks"]:
            if disk.get("device_type", "disk") == "disk" and disk.get("source"):
                vol_suffix = "" if idx == 0 else f"-{disk['device']}"
                idx += 1
                vol = self.create_volume("default", f"{new_name}{vol_suffix}.qcow2", 10, "qcow2")
                disk_map[disk["source"]] = vol["path"]
                disk["source"] = vol["path"]
                new_disks.append(disk)
            elif disk.get("device_type") == "cdrom" and not disk.get("source", "").endswith("-cidata.iso"):
                new_disks.append(disk)
        cloned["disks"] = new_disks
        for iface in cloned["interfaces"]:
            iface["mac"] = "52:54:00:" + ":".join(f"{random.randint(0, 255):02x}" for _ in range(3))
            iface["ip_address"] = None
        cloned["xml"] = build_cloned_domain_xml(
            src["xml"], new_name=new_name, disk_path_map=disk_map, description=cloned["description"]
        )
        self._vms[new_name] = cloned
        return self.get_vm(new_name)

    def list_snapshots(self, vm_name: str) -> list[dict]:
        vm = self._vms.get(vm_name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{vm_name}' introuvable.")
        return deepcopy(vm["snapshots"])

    def create_snapshot(self, vm_name: str, snap_name: str, description: str = "", *, quiesce: bool = False) -> dict:
        vm = self._vms.get(vm_name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{vm_name}' introuvable.")
        if any(s["name"] == snap_name for s in vm["snapshots"]):
            raise ResourceAlreadyExistsError(f"Le snapshot '{snap_name}' existe déjà.")
        for s in vm["snapshots"]:
            s["is_current"] = False
        snap = {
            "name": snap_name,
            "state": vm["state"],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "description": description,
            "is_current": True,
        }
        vm["snapshots"].append(snap)
        return deepcopy(snap)

    def get_guest_agent_info(self, vm_name: str) -> dict:
        vm = self._vms.get(vm_name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{vm_name}' introuvable.")
        if vm["state"] != "running":
            return build_unavailable_guest_info(
                vm_name,
                vm["state"],
                "La VM doit être démarrée pour contacter le QEMU Guest Agent.",
            )
        total_mb = float(vm["memory_mb"])
        avail_mb = round(total_mb * 0.58, 1)
        return {
            "vm_name": vm_name,
            "vm_state": vm["state"],
            "available": True,
            "reason": "",
            "hostname": vm_name,
            "os_name": "debian",
            "os_pretty_name": "Debian GNU/Linux 12 (bookworm)",
            "kernel_release": "6.1.0-28-amd64",
            "kernel_version": "#1 SMP PREEMPT_DYNAMIC Debian",
            "uptime_seconds": 3600 + self._tick * 5,
            "memory_total_mb": total_mb,
            "memory_available_mb": avail_mb,
            "memory_used_percent": 42.0,
            "filesystems": [
                {
                    "name": "/dev/vda1",
                    "mountpoint": "/",
                    "fs_type": "ext4",
                    "total_gb": 19.6,
                    "used_gb": 3.4,
                    "usage_percent": 17.3,
                },
                {
                    "name": "/dev/vda2",
                    "mountpoint": "/var",
                    "fs_type": "ext4",
                    "total_gb": 5.0,
                    "used_gb": 1.1,
                    "usage_percent": 22.0,
                },
            ],
            "interfaces": [
                {
                    "name": "eth0",
                    "mac": i["mac"],
                    "ip_addresses": [f"{i['ip_address']}/24"] if i.get("ip_address") else [],
                }
                for i in vm.get("interfaces", [])
            ],
            "users": ["debian"],
        }

    def guest_exec(
        self, vm_name: str, *, path: str, args: list[str] | None = None, timeout_seconds: int = 15
    ) -> dict:
        vm = self._vms.get(vm_name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{vm_name}' introuvable.")
        if vm["state"] != "running":
            raise InvalidStateTransitionError(
                f"La VM '{vm_name}' doit être démarrée pour exécuter une commande via le Guest Agent."
            )
        cmd = " ".join(args or [])
        if "uname" in cmd:
            stdout = f"Linux {vm_name} 6.1.0-28-amd64 #1 SMP PREEMPT_DYNAMIC x86_64 GNU/Linux\n"
            stderr, rc = "", 0
        elif "df" in cmd:
            stdout = "Filesystem      Size  Used Avail Use% Mounted on\n/dev/vda1        20G  3.4G   16G  18% /\n"
            stderr, rc = "", 0
        elif "free" in cmd:
            stdout = f"               total        used        free      available\nMem:            {vm['memory_mb']}         680         912         {int(vm['memory_mb'] * 0.58)}\n"
            stderr, rc = "", 0
        elif "false" in cmd or "exit 1" in cmd:
            stdout, stderr, rc = "", "Commande terminée avec code 1 (simulation)\n", 1
        else:
            stdout = f"[mock-qga] executed: {cmd}\n"
            stderr, rc = "", 0

        return {
            "vm_name": vm_name,
            "pid": 1042,
            "exited": True,
            "exit_code": rc,
            "stdout": stdout,
            "stderr": stderr,
            "duration_ms": 18,
        }

    def revert_snapshot(self, vm_name: str, snap_name: str) -> dict:
        vm = self._vms.get(vm_name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{vm_name}' introuvable.")
        target = next((s for s in vm["snapshots"] if s["name"] == snap_name), None)
        if not target:
            raise ResourceNotFoundError(f"Snapshot '{snap_name}' introuvable.")
        for s in vm["snapshots"]:
            s["is_current"] = s["name"] == snap_name
        vm["state"] = target["state"]
        return self.get_vm(vm_name)

    def delete_snapshot(self, vm_name: str, snap_name: str) -> None:
        vm = self._vms.get(vm_name)
        if not vm:
            raise ResourceNotFoundError(f"VM '{vm_name}' introuvable.")
        before = len(vm["snapshots"])
        vm["snapshots"] = [s for s in vm["snapshots"] if s["name"] != snap_name]
        if len(vm["snapshots"]) == before:
            raise ResourceNotFoundError(f"Snapshot '{snap_name}' introuvable.")

    def list_storage_pools(self) -> list[dict]:
        result = []
        for pool in self._pools.values():
            vols = list(pool["volumes"].values())
            alloc = sum(v["allocation_gb"] for v in vols)
            cap = pool["capacity_gb"]
            result.append(
                {
                    "name": pool["name"],
                    "state": pool["state"],
                    "autostart": pool["autostart"],
                    "path": pool["path"],
                    "capacity_gb": cap,
                    "allocation_gb": round(alloc, 2),
                    "available_gb": round(max(0.0, cap - alloc), 2),
                    "usage_percent": round((alloc / cap) * 100, 1) if cap > 0 else 0.0,
                    "volumes": deepcopy(vols),
                }
            )
        return result

    def create_volume(self, pool_name: str, vol_name: str, capacity_gb: int, fmt: str = "qcow2") -> dict:
        pool = self._pools.get(pool_name)
        if not pool:
            raise ResourceNotFoundError(f"Pool '{pool_name}' introuvable.")
        if vol_name in pool["volumes"]:
            raise ResourceAlreadyExistsError(f"Le volume '{vol_name}' existe déjà dans '{pool_name}'.")
        vol = {
            "name": vol_name,
            "path": f"{pool['path']}/{vol_name}",
            "format": fmt,
            "capacity_gb": float(capacity_gb),
            "allocation_gb": 0.1,
        }
        pool["volumes"][vol_name] = vol
        return deepcopy(vol)

    def delete_volume(self, pool_name: str, vol_name: str) -> None:
        pool = self._pools.get(pool_name)
        if not pool or vol_name not in pool["volumes"]:
            raise ResourceNotFoundError(f"Volume '{vol_name}' introuvable dans '{pool_name}'.")
        del pool["volumes"][vol_name]

    def list_networks(self) -> list[dict]:
        return deepcopy(list(self._networks.values()))

    def create_network(
        self,
        *,
        name: str,
        forward_mode: str,
        bridge_name: str,
        subnet_ip: str,
        netmask: str,
        dhcp_start: str,
        dhcp_end: str,
        autostart: bool,
    ) -> dict:
        if name in self._networks:
            raise ResourceAlreadyExistsError(f"Le réseau '{name}' existe déjà.")
        net = {
            "name": name,
            "uuid": str(uuid.uuid4()),
            "active": True,
            "autostart": autostart,
            "persistent": True,
            "bridge": bridge_name or f"virbr-{name[:6]}",
            "forward_mode": forward_mode,
            "cidr": f"{subnet_ip} ({netmask})",
            "dhcp_start": dhcp_start,
            "dhcp_end": dhcp_end,
            "leases": [],
        }
        self._networks[name] = net
        return deepcopy(net)

    def start_network(self, name: str) -> dict:
        net = self._networks.get(name)
        if not net:
            raise ResourceNotFoundError(f"Réseau '{name}' introuvable.")
        net["active"] = True
        return deepcopy(net)

    def stop_network(self, name: str) -> dict:
        net = self._networks.get(name)
        if not net:
            raise ResourceNotFoundError(f"Réseau '{name}' introuvable.")
        net["active"] = False
        return deepcopy(net)

    def delete_network(self, name: str) -> None:
        if name not in self._networks:
            raise ResourceNotFoundError(f"Réseau '{name}' introuvable.")
        del self._networks[name]

    def collect_raw_stats(self) -> RawHostCounters:
        self._tick += 1
        vm_counters = []
        total_cpu_ticks = self._tick * 1000
        busy_ticks = self._tick * 240
        used_mb = 1200.0
        for vm in self._vms.values():
            c = vm["_counters"]
            if vm["state"] == "running":
                c["cpu_ns"] += int(5e9 * 0.28 * vm["vcpus"])
                c["rd"] += 150_000
                c["wr"] += 90_000
                c["rx"] += 220_000
                c["tx"] += 110_000
                mem_used = vm["memory_mb"] * 0.62
                used_mb += mem_used
            else:
                mem_used = 0.0
            vm_counters.append(
                RawVMCounters(
                    name=vm["name"],
                    state=vm["state"],
                    vcpus=vm["vcpus"],
                    memory_total_mb=float(vm["memory_mb"]),
                    memory_used_mb=round(mem_used, 2),
                    cpu_time_ns=c["cpu_ns"],
                    disk_read_bytes=c["rd"],
                    disk_write_bytes=c["wr"],
                    net_rx_bytes=c["rx"],
                    net_tx_bytes=c["tx"],
                )
            )
        return RawHostCounters(
            hostname="kvm-node-mock",
            cpu_cores=8,
            cpu_busy_ticks=busy_ticks,
            cpu_total_ticks=total_cpu_ticks,
            memory_total_mb=16384.0,
            memory_used_mb=round(used_mb, 2),
            vms=vm_counters,
        )

    def ensure_base_image(self, pool_name: str, vol_name: str, source_url: str) -> dict:
        pool = self._pools.get(pool_name)
        if not pool:
            raise ResourceNotFoundError(f"Pool '{pool_name}' introuvable.")
        if vol_name in pool["volumes"]:
            return {"name": vol_name, "path": pool["volumes"][vol_name]["path"], "cached": True}
        vol = self.create_volume(pool_name, vol_name, 1, "qcow2")
        return {"name": vol_name, "path": vol["path"], "cached": False}

    def create_cloud_init_iso(self, pool_name: str, iso_name: str, user_data: str, meta_data: str) -> dict:
        pool = self._pools.get(pool_name)
        if not pool:
            raise ResourceNotFoundError(f"Pool '{pool_name}' introuvable.")
        pool["volumes"].pop(iso_name, None)
        vol = self.create_volume(pool_name, iso_name, 1, "raw")
        return {"name": iso_name, "path": vol["path"]}

    def open_graphics_socket(self, vm_name: str, protocol: str = "vnc"):
        self.get_vm(vm_name)
        raise DriverError(f"La console {protocol.upper()} n'est pas disponible en mode simulateur (mock).")
