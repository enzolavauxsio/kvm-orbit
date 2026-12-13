"""Real KVM hypervisor driver executing virsh & system telemetry over SSH."""

import base64
from datetime import datetime, timezone
import json
import logging
import shlex
import threading
import time
from xml.etree import ElementTree as ET

import paramiko

from .base import (
    DriverError,
    HypervisorConnectionError,
    HypervisorDriver,
    InvalidStateTransitionError,
    RawHostCounters,
    RawVMCounters,
    ResourceAlreadyExistsError,
    ResourceNotFoundError,
)
from .qga_helpers import build_unavailable_guest_info, collect_guest_agent_info, run_guest_exec
from .xml_builder import (
    add_disk_to_domain_xml,
    add_interface_to_domain_xml,
    build_cloned_domain_xml,
    build_domain_xml,
    build_network_xml,
    build_snapshot_xml,
    build_volume_xml,
    next_free_disk_device,
    parse_domain_xml,
    parse_network_xml,
    parse_snapshot_xml,
    remove_disk_from_domain_xml,
    remove_interface_from_domain_xml,
    set_cdrom_in_domain_xml,
    update_domain_resources_xml,
)

logger = logging.getLogger("kvm_orbit.driver.ssh")

LIBVIRT_STATE_MAP = {
    "0": "unknown",
    "1": "running",
    "2": "running",  # blocked/idle
    "3": "paused",
    "4": "shutting_down",
    "5": "shutoff",
    "6": "crashed",
    "7": "suspended",
}


class SSHVirshDriver(HypervisorDriver):
    """Connects to a remote Linux KVM VM/host over SSH and drives libvirt via virsh."""

    driver_mode = "ssh"

    def __init__(
        self,
        *,
        host: str,
        port: int = 22,
        username: str = "root",
        key_path: str = "",
        password: str = "",
        libvirt_uri: str = "qemu:///system",
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.key_path = key_path
        self.password = password
        self.libvirt_uri = libvirt_uri
        self._client: paramiko.SSHClient | None = None
        self._lock = threading.Lock()

    def _ensure_connected(self) -> paramiko.SSHClient:
        if self._client is not None:
            transport = self._client.get_transport()
            if transport is not None and transport.is_active():
                return self._client
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        connect_kwargs: dict = {
            "hostname": self.host,
            "port": self.port,
            "username": self.username,
            "timeout": 10,
            "banner_timeout": 10,
            "auth_timeout": 10,
        }
        if self.key_path:
            connect_kwargs["key_filename"] = self.key_path
        if self.password:
            connect_kwargs["password"] = self.password

        try:
            client.connect(**connect_kwargs)
            self._client = client
            return client
        except Exception as exc:
            raise HypervisorConnectionError(
                f"Impossible de se connecter en SSH à {self.username}@{self.host}:{self.port} ({exc})"
            ) from exc

    def _run(self, command: str, *, check: bool = True, timeout: int = 20) -> str:
        with self._lock:
            client = self._ensure_connected()
            try:
                _, stdout, stderr = client.exec_command(command, timeout=timeout)
                exit_code = stdout.channel.recv_exit_status()
                out = stdout.read().decode("utf-8", errors="replace").strip()
                err = stderr.read().decode("utf-8", errors="replace").strip()
            except Exception as exc:
                self._client = None
                raise HypervisorConnectionError(f"Erreur d'exécution SSH sur {self.host}: {exc}") from exc

        if check and exit_code != 0:
            lower = err.lower()
            if "domain not found" in lower or "not found" in lower or "no storage vol" in lower or "no network" in lower:
                raise ResourceNotFoundError(err or f"Ressource introuvable (code {exit_code})")
            if "already exists" in lower:
                raise ResourceAlreadyExistsError(err)
            if "domain is not running" in lower or "domain is already running" in lower or "already active" in lower or "not active" in lower:
                raise InvalidStateTransitionError(err)
            raise DriverError(err or f"Commande échouée (code {exit_code}): {command}")
        return out

    def _virsh(self, subcmd: str, *, check: bool = True, timeout: int = 25) -> str:
        cmd = f"LC_ALL=C.UTF-8 virsh -c {shlex.quote(self.libvirt_uri)} {subcmd}"
        return self._run(cmd, check=check, timeout=timeout)

    def _virsh_with_xml(self, virsh_prefix: str, xml_content: str, extra_args: str = "") -> str:
        b64 = base64.b64encode(xml_content.encode("utf-8")).decode("ascii")
        cmd = (
            f"tmp=$(mktemp /tmp/kvm_orbit_XXXXXX.xml) && "
            f"printf %s {shlex.quote(b64)} | base64 -d > \"$tmp\" && "
            f"LC_ALL=C.UTF-8 virsh -c {shlex.quote(self.libvirt_uri)} {virsh_prefix} \"$tmp\" {extra_args}; "
            f"rc=$?; rm -f \"$tmp\"; exit $rc"
        )
        return self._run(cmd, check=True, timeout=30)

    def get_host_info(self) -> dict:
        script = (
            "hostname; echo '---'; "
            "uname -m; echo '---'; "
            "nproc; echo '---'; "
            "awk '/^MemTotal:/{t=$2} /^MemAvailable:/{a=$2} END{printf \"%d %d\\n\", t/1024, a/1024}' /proc/meminfo; echo '---'; "
            "cut -d. -f1 /proc/uptime; echo '---'; "
            "lscpu 2>/dev/null | awk -F: '/Model name/{gsub(/^[ \\t]+/,\"\",$2); print $2; exit}'; echo '---'; "
            f"LC_ALL=C virsh -c {shlex.quote(self.libvirt_uri)} version --daemon 2>/dev/null || echo 'libvirt'"
        )
        raw = self._run(script)
        parts = [p.strip() for p in raw.split("---")]
        hostname = parts[0] if len(parts) > 0 else self.host
        arch = parts[1] if len(parts) > 1 else "x86_64"
        cores = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1
        mem_parts = (parts[3] if len(parts) > 3 else "0 0").split()
        mem_total = int(mem_parts[0]) if len(mem_parts) > 0 and mem_parts[0].isdigit() else 0
        mem_free = int(mem_parts[1]) if len(mem_parts) > 1 and mem_parts[1].isdigit() else 0
        uptime = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
        cpu_model = parts[5] if len(parts) > 5 and parts[5] else "KVM Virtual/Host CPU"
        version_text = " | ".join(line.strip() for line in (parts[6] if len(parts) > 6 else "").splitlines() if line.strip())

        vms = self.list_vms()
        active_vms = sum(1 for vm in vms if vm["state"] == "running")

        return {
            "hostname": hostname,
            "driver_mode": self.driver_mode,
            "libvirt_uri": self.libvirt_uri,
            "hypervisor_version": version_text or "QEMU/KVM",
            "architecture": arch,
            "cpu_model": cpu_model,
            "cpu_cores": cores,
            "memory_total_mb": mem_total,
            "memory_free_mb": mem_free,
            "uptime_seconds": uptime,
            "connected": True,
            "active_vms": active_vms,
            "total_vms": len(vms),
        }

    def _parse_domstats(self) -> dict[str, dict[str, str]]:
        raw = self._virsh("domstats", check=False)
        stats: dict[str, dict[str, str]] = {}
        current: str | None = None
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("Domain:"):
                current = line.split(":", 1)[1].strip().strip("'\"")
                stats[current] = {}
            elif current and "=" in line:
                k, v = line.split("=", 1)
                stats[current][k.strip()] = v.strip()
        return stats

    def list_vms(self) -> list[dict]:
        names_raw = self._virsh("list --all --name")
        names = [n.strip() for n in names_raw.splitlines() if n.strip()]
        domstats = self._parse_domstats()
        autostart_names = set(self._virsh("list --all --autostart --name", check=False).splitlines())

        vms = []
        for name in names:
            st = domstats.get(name, {})
            state_code = st.get("state.state", "")
            state = LIBVIRT_STATE_MAP.get(state_code, "")
            if not state:
                state = self._virsh(f"domstate {shlex.quote(name)}", check=False).splitlines()[0].strip() if name else "unknown"
                state = state.replace("shut off", "shutoff")

            uuid = self._virsh(f"domuuid {shlex.quote(name)}", check=False).strip()
            vcpus = int(st.get("vcpu.current", st.get("vcpu.maximum", "1")) or 1)
            mem_kb = int(st.get("balloon.maximum", "0") or 0)
            memory_mb = mem_kb // 1024 if mem_kb else 0
            if memory_mb == 0:
                xml_str = self._virsh(f"dumpxml {shlex.quote(name)}", check=False)
                if xml_str:
                    parsed = parse_domain_xml(xml_str)
                    memory_mb = parsed["memory_mb"]
                    vcpus = parsed["vcpus"]
                    networks = [i["network"] for i in parsed["interfaces"] if i["network"]]
                else:
                    networks = []
            else:
                xml_str = self._virsh(f"dumpxml {shlex.quote(name)}", check=False)
                networks = [i["network"] for i in parse_domain_xml(xml_str)["interfaces"] if i["network"]] if xml_str else []

            vms.append(
                {
                    "name": name,
                    "uuid": uuid,
                    "state": state,
                    "vcpus": vcpus,
                    "memory_mb": memory_mb,
                    "autostart": name in autostart_names,
                    "cpu_percent": 0.0,
                    "memory_percent": 0.0,
                    "networks": networks,
                }
            )
        return vms

    def get_vm(self, name: str) -> dict:
        qname = shlex.quote(name)
        xml_str = self._virsh(f"dumpxml {qname}")
        parsed = parse_domain_xml(xml_str)
        state = self._virsh(f"domstate {qname}").strip().replace("shut off", "shutoff")
        autostart_names = set(self._virsh("list --all --autostart --name", check=False).splitlines())

        if state == "running":
            if parsed.get("vnc_port") is None:
                disp = self._virsh(f"vncdisplay {qname}", check=False).strip()
                if disp and ":" in disp:
                    try:
                        parsed["vnc_port"] = 5900 + int(disp.rsplit(":", 1)[1])
                    except ValueError:
                        pass
            if parsed.get("spice_port") is None:
                sdisp = self._virsh(f"domdisplay {qname} --type spice", check=False).strip()
                if sdisp.startswith("spice://") and ":" in sdisp[8:]:
                    try:
                        parsed["spice_port"] = int(sdisp.rsplit(":", 1)[1])
                    except ValueError:
                        pass
            ifaddr_raw = self._virsh(f"domifaddr {qname} --source agent 2>/dev/null || LC_ALL=C virsh -c {shlex.quote(self.libvirt_uri)} domifaddr {qname}", check=False)
            mac_to_ip: dict[str, str] = {}
            for line in ifaddr_raw.splitlines()[2:]:
                cols = line.split()
                if len(cols) >= 4:
                    mac_to_ip[cols[1].lower()] = cols[3].split("/")[0]
            for iface in parsed["interfaces"]:
                ip = mac_to_ip.get(iface["mac"].lower())
                if ip:
                    iface["ip_address"] = ip

        return {
            **parsed,
            "state": state,
            "autostart": name in autostart_names,
            "cpu_percent": 0.0,
            "memory_percent": 0.0,
            "networks": [i["network"] for i in parsed["interfaces"] if i["network"]],
        }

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
        existing = [vm["name"] for vm in self.list_vms()]
        if name in existing:
            raise ResourceAlreadyExistsError(f"La VM '{name}' existe déjà.")

        if iso_path.strip():
            iso_exists = self._run(f"test -f {shlex.quote(iso_path.strip())} && echo yes || echo no", check=False).strip()
            if iso_exists != "yes":
                raise ResourceNotFoundError(f"Fichier ISO introuvable sur l'hôte KVM : '{iso_path.strip()}'")

        vol_name = f"{name}.qcow2"
        vol = self.create_volume(pool_name, vol_name, disk_gb, "qcow2", backing_path=backing_image_path)
        has_kvm = self._run("test -e /dev/kvm && echo yes || echo no", check=False).strip() == "yes"
        xml_str = build_domain_xml(
            name=name,
            vcpus=vcpus,
            memory_mb=memory_mb,
            disk_path=vol["path"],
            network_name=network_name,
            iso_path=iso_path,
            description=description,
            domain_type="kvm" if has_kvm else "qemu",
            graphics_type=graphics_type,
            keymap=keymap,
            cloud_init_iso_path=cloud_init_iso_path,
        )
        try:
            self._virsh_with_xml("define", xml_str)
            if autostart:
                self._virsh(f"autostart {shlex.quote(name)}")
        except Exception:
            # Rollback volume if define failed
            try:
                self.delete_volume(pool_name, vol_name)
            except Exception:
                pass
            raise
        return self.get_vm(name)

    def start_vm(self, name: str) -> dict:
        self._virsh(f"start {shlex.quote(name)}")
        return self.get_vm(name)

    def shutdown_vm(self, name: str) -> dict:
        self._virsh(f"shutdown {shlex.quote(name)}")
        return self.get_vm(name)

    def destroy_vm(self, name: str) -> dict:
        self._virsh(f"destroy {shlex.quote(name)}")
        return self.get_vm(name)

    def reboot_vm(self, name: str) -> dict:
        self._virsh(f"reboot {shlex.quote(name)}")
        return self.get_vm(name)

    def suspend_vm(self, name: str) -> dict:
        self._virsh(f"suspend {shlex.quote(name)}")
        return self.get_vm(name)

    def resume_vm(self, name: str) -> dict:
        self._virsh(f"resume {shlex.quote(name)}")
        return self.get_vm(name)

    def delete_vm(self, name: str, *, delete_storage: bool = False) -> None:
        vm = self.get_vm(name)
        if vm["state"] in ("running", "paused", "suspended"):
            self._virsh(f"destroy {shlex.quote(name)}")
        self._virsh(f"undefine {shlex.quote(name)} --snapshots-metadata")
        if delete_storage:
            for disk in vm.get("disks", []):
                src = disk.get("source", "")
                if not src:
                    continue
                is_cidata = src.lower().endswith("-cidata.iso")
                if disk.get("device_type") == "cdrom" and not is_cidata:
                    continue
                if src.lower().endswith(".iso") and not is_cidata:
                    continue
                self._virsh(f"vol-delete {shlex.quote(src)}", check=False)

    def _require_shutoff_xml(self, name: str) -> tuple[dict, str]:
        vm = self.get_vm(name)
        if vm["state"] != "shutoff":
            raise InvalidStateTransitionError(
                f"La VM '{name}' doit être arrêtée (shutoff) pour modifier son matériel ou la cloner."
            )
        xml_str = self._virsh(f"dumpxml --inactive {shlex.quote(name)}")
        return vm, xml_str

    def update_vm_resources(
        self, name: str, *, vcpus: int | None = None, memory_mb: int | None = None, autostart: bool | None = None
    ) -> dict:
        vm = self.get_vm(name)
        if vcpus is not None or memory_mb is not None:
            if vm["state"] != "shutoff":
                raise InvalidStateTransitionError(
                    f"Arrêtez la VM '{name}' avant de modifier ses vCPU ou sa RAM."
                )
            xml_str = self._virsh(f"dumpxml --inactive {shlex.quote(name)}")
            updated_xml = update_domain_resources_xml(xml_str, vcpus=vcpus, memory_mb=memory_mb)
            self._virsh_with_xml("define", updated_xml)
        if autostart is not None:
            flag = "" if autostart else "--disable"
            self._virsh(f"autostart {flag} {shlex.quote(name)}".strip())
        return self.get_vm(name)

    def attach_disk(
        self, name: str, *, pool_name: str, vol_name: str = "", capacity_gb: int = 10, bus: str = "virtio"
    ) -> dict:
        vm, xml_str = self._require_shutoff_xml(name)
        existing_devs = [d["device"] for d in vm.get("disks", [])]
        device = next_free_disk_device(existing_devs, bus=bus)

        if vol_name.strip():
            disk_path = self._virsh(f"vol-path {shlex.quote(vol_name.strip())} --pool {shlex.quote(pool_name)}").strip()
            fmt = "raw" if vol_name.strip().endswith(".img") else "qcow2"
        else:
            generated_name = f"{name}-{device}.qcow2"
            vol = self.create_volume(pool_name, generated_name, capacity_gb, "qcow2")
            disk_path = vol["path"]
            fmt = "qcow2"

        updated_xml = add_disk_to_domain_xml(xml_str, disk_path=disk_path, device=device, fmt=fmt, bus=bus)
        self._virsh_with_xml("define", updated_xml)
        return self.get_vm(name)

    def detach_disk(self, name: str, device: str) -> dict:
        vm, xml_str = self._require_shutoff_xml(name)
        if device == "vda":
            raise InvalidStateTransitionError("Impossible de détacher le disque système principal (vda).")
        if not any(d["device"] == device and d.get("device_type", "disk") == "disk" for d in vm.get("disks", [])):
            raise ResourceNotFoundError(f"Disque '{device}' introuvable sur '{name}'.")
        updated_xml = remove_disk_from_domain_xml(xml_str, device)
        self._virsh_with_xml("define", updated_xml)
        return self.get_vm(name)

    def set_cdrom(self, name: str, iso_path: str) -> dict:
        _, xml_str = self._require_shutoff_xml(name)
        clean_iso = iso_path.strip()
        if clean_iso:
            exists = self._run(f"test -f {shlex.quote(clean_iso)} && echo yes || echo no", check=False).strip()
            if exists != "yes":
                raise ResourceNotFoundError(f"Fichier ISO introuvable sur l'hôte KVM : '{clean_iso}'")
        updated_xml = set_cdrom_in_domain_xml(xml_str, clean_iso)
        self._virsh_with_xml("define", updated_xml)
        return self.get_vm(name)

    def attach_interface(self, name: str, *, network_name: str, model: str = "virtio") -> dict:
        _, xml_str = self._require_shutoff_xml(name)
        nets = [n["name"] for n in self.list_networks()]
        if network_name not in nets:
            raise ResourceNotFoundError(f"Réseau '{network_name}' introuvable.")
        updated_xml = add_interface_to_domain_xml(xml_str, network_name=network_name, model=model)
        self._virsh_with_xml("define", updated_xml)
        return self.get_vm(name)

    def detach_interface(self, name: str, mac: str) -> dict:
        vm, xml_str = self._require_shutoff_xml(name)
        if not any(i["mac"].lower() == mac.lower().strip() for i in vm.get("interfaces", [])):
            raise ResourceNotFoundError(f"Interface '{mac}' introuvable sur '{name}'.")
        updated_xml = remove_interface_from_domain_xml(xml_str, mac)
        self._virsh_with_xml("define", updated_xml)
        return self.get_vm(name)

    def clone_vm(self, name: str, *, new_name: str, description: str = "", linked_clone: bool = True) -> dict:
        if new_name in [v["name"] for v in self.list_vms()]:
            raise ResourceAlreadyExistsError(f"La VM '{new_name}' existe déjà.")
        vm, xml_str = self._require_shutoff_xml(name)

        disk_map: dict[str, str] = {}
        created_vols: list[str] = []
        try:
            idx = 0
            for disk in vm.get("disks", []):
                if disk.get("device_type", "disk") != "disk" or not disk.get("source"):
                    continue
                src_path = disk["source"]
                pool_name = self._virsh(f"vol-pool {shlex.quote(src_path)}", check=False).strip() or "default"
                vol_suffix = "" if idx == 0 else f"-{disk['device']}"
                target_vol = f"{new_name}{vol_suffix}.qcow2"
                idx += 1

                if linked_clone:
                    vol = self.create_volume(pool_name, target_vol, 0, "qcow2", backing_path=src_path)
                    disk_map[src_path] = vol["path"]
                else:
                    src_vol = self._virsh(f"vol-name {shlex.quote(src_path)}").strip()
                    self._virsh(
                        f"vol-clone {shlex.quote(src_vol)} {shlex.quote(target_vol)} --pool {shlex.quote(pool_name)}",
                        timeout=180,
                    )
                    cloned_path = self._virsh(
                        f"vol-path {shlex.quote(target_vol)} --pool {shlex.quote(pool_name)}"
                    ).strip()
                    disk_map[src_path] = cloned_path
                created_vols.append(disk_map[src_path])

            cloned_xml = build_cloned_domain_xml(
                xml_str,
                new_name=new_name,
                disk_path_map=disk_map,
                description=description or f"Clone de {name}",
            )
            self._virsh_with_xml("define", cloned_xml)
        except Exception:
            for vpath in created_vols:
                self._virsh(f"vol-delete {shlex.quote(vpath)}", check=False)
            raise
        return self.get_vm(new_name)

    def list_snapshots(self, vm_name: str) -> list[dict]:
        qname = shlex.quote(vm_name)
        self.get_vm(vm_name)
        names_raw = self._virsh(f"snapshot-list {qname} --name", check=False)
        current_name = self._virsh(f"snapshot-current {qname} --name", check=False).strip()
        snaps = []
        for snap_name in [n.strip() for n in names_raw.splitlines() if n.strip()]:
            xml_str = self._virsh(f"snapshot-dumpxml {qname} {shlex.quote(snap_name)}", check=False)
            meta = parse_snapshot_xml(xml_str) if xml_str else {"state": "unknown", "description": "", "creation_time": ""}
            created = meta["creation_time"]
            if created.isdigit():
                created = datetime.fromtimestamp(int(created), tz=timezone.utc).isoformat()
            snaps.append(
                {
                    "name": snap_name,
                    "state": meta["state"],
                    "created_at": created,
                    "description": meta["description"],
                    "is_current": snap_name == current_name,
                }
            )
        return snaps

    def create_snapshot(self, vm_name: str, snap_name: str, description: str = "", *, quiesce: bool = False) -> dict:
        vm = self.get_vm(vm_name)
        snap_xml = build_snapshot_xml(snap_name, description)
        frozen = False
        if quiesce and vm["state"] == "running":
            self._virsh(f"domfsfreeze {shlex.quote(vm_name)}")
            frozen = True
        try:
            self._virsh_with_xml(f"snapshot-create {shlex.quote(vm_name)}", snap_xml)
        finally:
            if frozen:
                self._virsh(f"domfsthaw {shlex.quote(vm_name)}", check=False)
        snaps = self.list_snapshots(vm_name)
        for snap in snaps:
            if snap["name"] == snap_name:
                return snap
        return {"name": snap_name, "state": "shutoff", "created_at": datetime.now(timezone.utc).isoformat(), "description": description, "is_current": True}

    def _qga_call(self, vm_name: str, payload: dict, timeout: int = 5) -> dict:
        raw = self._virsh(
            f"qemu-agent-command {shlex.quote(vm_name)} {shlex.quote(json.dumps(payload))} --timeout {int(timeout)}",
            timeout=max(10, timeout + 5),
        )
        return json.loads(raw)

    def get_guest_agent_info(self, vm_name: str) -> dict:
        vm = self.get_vm(vm_name)
        if vm["state"] != "running":
            return build_unavailable_guest_info(
                vm_name,
                vm["state"],
                "La VM doit être démarrée pour contacter le QEMU Guest Agent.",
            )
        return collect_guest_agent_info(
            vm_name,
            vm["state"],
            lambda payload: self._qga_call(vm_name, payload, timeout=4),
        )

    def guest_exec(
        self, vm_name: str, *, path: str, args: list[str] | None = None, timeout_seconds: int = 15
    ) -> dict:
        vm = self.get_vm(vm_name)
        if vm["state"] != "running":
            raise InvalidStateTransitionError(
                f"La VM '{vm_name}' doit être démarrée pour exécuter une commande via le Guest Agent."
            )
        return run_guest_exec(
            vm_name,
            lambda payload: self._qga_call(vm_name, payload, timeout=5),
            path=path,
            args=args,
            timeout_seconds=timeout_seconds,
        )

    def revert_snapshot(self, vm_name: str, snap_name: str) -> dict:
        self._virsh(f"snapshot-revert {shlex.quote(vm_name)} {shlex.quote(snap_name)}")
        return self.get_vm(vm_name)

    def delete_snapshot(self, vm_name: str, snap_name: str) -> None:
        self._virsh(f"snapshot-delete {shlex.quote(vm_name)} {shlex.quote(snap_name)}")

    def list_storage_pools(self) -> list[dict]:
        pool_names = [n.strip() for n in self._virsh("pool-list --all --name").splitlines() if n.strip()]
        pools = []
        for pname in pool_names:
            qp = shlex.quote(pname)
            info_raw = self._virsh(f"pool-info {qp}")
            info: dict[str, str] = {}
            for line in info_raw.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    info[k.strip().lower()] = v.strip()

            xml_str = self._virsh(f"pool-dumpxml {qp}", check=False)
            pool_path = ""
            if xml_str:
                try:
                    pool_path = ET.fromstring(xml_str).findtext("./target/path", default="")
                except ET.ParseError:
                    pass

            cap_gb = self._parse_size_to_gb(info.get("capacity", "0"))
            alloc_gb = self._parse_size_to_gb(info.get("allocation", "0"))
            avail_gb = self._parse_size_to_gb(info.get("available", "0"))
            usage_pct = round((alloc_gb / cap_gb) * 100, 1) if cap_gb > 0 else 0.0

            volumes = []
            if info.get("state", "").lower() == "running":
                self._virsh(f"pool-refresh {qp}", check=False)
                vol_raw = self._virsh(f"vol-list {qp} --details", check=False)
                for line in vol_raw.splitlines()[2:]:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    cols = [c.strip() for c in stripped.split("  ") if c.strip()]
                    if len(cols) >= 5:
                        vname, vpath, vtype, vcap_str, valloc_str = cols[0], cols[1], cols[2], cols[3], cols[4]
                        if vtype == "dir":
                            continue
                        vcap = self._parse_size_to_gb(vcap_str)
                        valloc = self._parse_size_to_gb(valloc_str)
                    else:
                        parts = stripped.split()
                        if len(parts) < 2:
                            continue
                        vname, vpath, vcap, valloc = parts[0], parts[1], 0.0, 0.0
                    fmt = "qcow2" if vname.endswith(".qcow2") else ("iso" if vname.endswith(".iso") else "raw")
                    volumes.append(
                        {
                            "name": vname,
                            "path": vpath,
                            "format": fmt,
                            "capacity_gb": round(vcap, 2),
                            "allocation_gb": round(valloc, 2),
                        }
                    )

            pools.append(
                {
                    "name": pname,
                    "state": info.get("state", "unknown"),
                    "autostart": info.get("autostart", "no").lower() == "yes",
                    "path": pool_path,
                    "capacity_gb": round(cap_gb, 2),
                    "allocation_gb": round(alloc_gb, 2),
                    "available_gb": round(avail_gb, 2),
                    "usage_percent": usage_pct,
                    "volumes": volumes,
                }
            )
        return pools

    @staticmethod
    def _parse_size_to_gb(text: str) -> float:
        parts = text.strip().split()
        if not parts:
            return 0.0
        try:
            val = float(parts[0])
        except ValueError:
            return 0.0
        unit = parts[1].lower() if len(parts) > 1 else "b"
        if unit.startswith("t"):
            return val * 1024.0
        if unit.startswith("g"):
            return val
        if unit.startswith("m"):
            return val / 1024.0
        if unit.startswith("k"):
            return val / (1024.0 * 1024.0)
        return val / (1024.0 ** 3)

    def create_volume(
        self,
        pool_name: str,
        vol_name: str,
        capacity_gb: int,
        fmt: str = "qcow2",
        *,
        backing_path: str = "",
        capacity_bytes: int | None = None,
    ) -> dict:
        effective_bytes = capacity_bytes
        if backing_path.strip() and capacity_bytes is None:
            binfo = self._virsh(f"vol-info {shlex.quote(backing_path.strip())} --bytes", check=False)
            for line in binfo.splitlines():
                if line.lower().startswith("capacity:"):
                    raw_val = line.split(":", 1)[1].strip().split()[0]
                    if raw_val.isdigit():
                        backing_bytes = int(raw_val)
                        requested_bytes = int(capacity_gb) * (1024 ** 3)
                        if requested_bytes < backing_bytes:
                            effective_bytes = backing_bytes
                        break
        vol_xml = build_volume_xml(
            vol_name,
            capacity_gb,
            fmt,
            capacity_bytes=effective_bytes,
            backing_path=backing_path,
        )
        self._virsh_with_xml(f"vol-create {shlex.quote(pool_name)}", vol_xml)
        path = self._virsh(f"vol-path {shlex.quote(vol_name)} --pool {shlex.quote(pool_name)}")
        return {
            "name": vol_name,
            "path": path.strip(),
            "format": fmt,
            "capacity_gb": float(capacity_gb),
            "allocation_gb": 0.0,
        }

    def ensure_base_image(self, pool_name: str, vol_name: str, source_url: str) -> dict:
        qpool = shlex.quote(pool_name)
        qvol = shlex.quote(vol_name)
        self._virsh(f"pool-refresh {qpool}", check=False)
        existing_path = self._virsh(f"vol-path {qvol} --pool {qpool}", check=False).strip()
        if existing_path and not existing_path.lower().startswith("error:"):
            return {"name": vol_name, "path": existing_path, "cached": True}

        tmp_file = f"/tmp/kvm_orbit_base_{int(time.time())}.qcow2"
        qtmp = shlex.quote(tmp_file)
        try:
            self._run(f"wget -q -O {qtmp} {shlex.quote(source_url)}", timeout=180)
            size_out = self._run(f"stat -c %s {qtmp}")
            file_bytes = int(size_out.strip())
            self.create_volume(pool_name, vol_name, 0, "qcow2", capacity_bytes=file_bytes)
            self._virsh(f"vol-upload {qvol} {qtmp} --pool {qpool}", timeout=180)
            path = self._virsh(f"vol-path {qvol} --pool {qpool}").strip()
            return {"name": vol_name, "path": path, "cached": False}
        finally:
            self._run(f"rm -f {qtmp}", check=False)

    def create_cloud_init_iso(self, pool_name: str, iso_name: str, user_data: str, meta_data: str) -> dict:
        qpool = shlex.quote(pool_name)
        qiso = shlex.quote(iso_name)
        self._virsh(f"vol-delete {qiso} --pool {qpool}", check=False)
        ud_b64 = base64.b64encode(user_data.encode("utf-8")).decode("ascii")
        md_b64 = base64.b64encode(meta_data.encode("utf-8")).decode("ascii")
        tmpdir = f"/tmp/kvm_orbit_ci_{int(time.time() * 1000)}"
        qdir = shlex.quote(tmpdir)
        try:
            build_cmd = (
                f"mkdir -p {qdir} && "
                f"printf %s {shlex.quote(ud_b64)} | base64 -d > {qdir}/user-data && "
                f"printf %s {shlex.quote(md_b64)} | base64 -d > {qdir}/meta-data && "
                f"(genisoimage -output {qdir}/seed.iso -volid cidata -joliet -rock {qdir}/user-data {qdir}/meta-data 2>/dev/null "
                f"|| mkisofs -output {qdir}/seed.iso -V cidata -J -R {qdir}/user-data {qdir}/meta-data) && "
                f"stat -c %s {qdir}/seed.iso"
            )
            size_bytes = int(self._run(build_cmd, timeout=30).splitlines()[-1].strip())
            self.create_volume(pool_name, iso_name, 0, "raw", capacity_bytes=size_bytes)
            self._virsh(f"vol-upload {qiso} {qdir}/seed.iso --pool {qpool}", timeout=30)
            path = self._virsh(f"vol-path {qiso} --pool {qpool}").strip()
            return {"name": iso_name, "path": path}
        finally:
            self._run(f"rm -rf {qdir}", check=False)

    def delete_volume(self, pool_name: str, vol_name: str) -> None:
        self._virsh(f"vol-delete {shlex.quote(vol_name)} --pool {shlex.quote(pool_name)}")

    def list_networks(self) -> list[dict]:
        net_names = [n.strip() for n in self._virsh("net-list --all --name").splitlines() if n.strip()]
        nets = []
        for nname in net_names:
            qn = shlex.quote(nname)
            info_raw = self._virsh(f"net-info {qn}")
            info: dict[str, str] = {}
            for line in info_raw.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    info[k.strip().lower()] = v.strip()
            xml_str = self._virsh(f"net-dumpxml {qn}")
            parsed = parse_network_xml(xml_str)
            leases = []
            if info.get("active", "no").lower() == "yes":
                leases_raw = self._virsh(f"net-dhcp-leases {qn}", check=False)
                for line in leases_raw.splitlines()[2:]:
                    cols = line.split()
                    if len(cols) >= 6:
                        leases.append(
                            {
                                "expiry_time": f"{cols[0]} {cols[1]}",
                                "mac": cols[2],
                                "ip_address": cols[4].split("/")[0],
                                "hostname": cols[5] if cols[5] != "-" else "",
                            }
                        )
            nets.append(
                {
                    "name": nname,
                    "uuid": info.get("uuid", parsed["uuid"]),
                    "active": info.get("active", "no").lower() == "yes",
                    "autostart": info.get("autostart", "no").lower() == "yes",
                    "persistent": info.get("persistent", "yes").lower() == "yes",
                    "bridge": info.get("bridge", parsed["bridge"]),
                    "forward_mode": parsed["forward_mode"],
                    "cidr": parsed["cidr"],
                    "dhcp_start": parsed["dhcp_start"],
                    "dhcp_end": parsed["dhcp_end"],
                    "leases": leases,
                }
            )
        return nets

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
        xml_str = build_network_xml(
            name=name,
            forward_mode=forward_mode,
            bridge_name=bridge_name,
            subnet_ip=subnet_ip,
            netmask=netmask,
            dhcp_start=dhcp_start,
            dhcp_end=dhcp_end,
        )
        self._virsh_with_xml("net-define", xml_str)
        self._virsh(f"net-start {shlex.quote(name)}")
        if autostart:
            self._virsh(f"net-autostart {shlex.quote(name)}")
        for net in self.list_networks():
            if net["name"] == name:
                return net
        raise DriverError(f"Réseau '{name}' créé mais introuvable lors de la relecture.")

    def start_network(self, name: str) -> dict:
        self._virsh(f"net-start {shlex.quote(name)}")
        return next(n for n in self.list_networks() if n["name"] == name)

    def stop_network(self, name: str) -> dict:
        self._virsh(f"net-destroy {shlex.quote(name)}")
        return next(n for n in self.list_networks() if n["name"] == name)

    def delete_network(self, name: str) -> None:
        nets = [n for n in self.list_networks() if n["name"] == name]
        if not nets:
            raise ResourceNotFoundError(f"Réseau '{name}' introuvable.")
        if nets[0]["active"]:
            self._virsh(f"net-destroy {shlex.quote(name)}")
        self._virsh(f"net-undefine {shlex.quote(name)}")

    def collect_raw_stats(self) -> RawHostCounters:
        script = (
            "hostname; echo '---'; "
            "nproc; echo '---'; "
            "head -n 1 /proc/stat; echo '---'; "
            "awk '/^MemTotal:/{t=$2} /^MemAvailable:/{a=$2} END{printf \"%d %d\\n\", t/1024, (t-a)/1024}' /proc/meminfo; echo '---'; "
            f"LC_ALL=C virsh -c {shlex.quote(self.libvirt_uri)} domstats 2>/dev/null || true"
        )
        raw = self._run(script, timeout=15)
        parts = [p.strip() for p in raw.split("---")]
        hostname = parts[0] if len(parts) > 0 else self.host
        cores = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1

        cpu_line = parts[2].split()[1:] if len(parts) > 2 else []
        ticks = [int(x) for x in cpu_line if x.isdigit()]
        total_ticks = sum(ticks)
        idle_ticks = ticks[3] + (ticks[4] if len(ticks) > 4 else 0) if len(ticks) >= 4 else 0
        busy_ticks = max(0, total_ticks - idle_ticks)

        mem_vals = (parts[3] if len(parts) > 3 else "0 0").split()
        mem_total = float(mem_vals[0]) if len(mem_vals) > 0 else 0.0
        mem_used = float(mem_vals[1]) if len(mem_vals) > 1 else 0.0

        domstats_text = parts[4] if len(parts) > 4 else ""
        parsed_vms: list[RawVMCounters] = []
        current_name: str | None = None
        current_map: dict[str, str] = {}

        def flush_vm():
            if not current_name:
                return
            state = LIBVIRT_STATE_MAP.get(current_map.get("state.state", "5"), "shutoff")
            vcpus = int(current_map.get("vcpu.current", "1") or 1)
            mem_max_kb = int(current_map.get("balloon.maximum", "0") or 0)
            mem_rss_kb = int(current_map.get("balloon.rss", "0") or 0)
            cpu_time_ns = int(current_map.get("cpu.time", "0") or 0)

            rd_bytes = sum(
                int(v) for k, v in current_map.items() if k.startswith("block.") and k.endswith(".rd.bytes") and v.isdigit()
            )
            wr_bytes = sum(
                int(v) for k, v in current_map.items() if k.startswith("block.") and k.endswith(".wr.bytes") and v.isdigit()
            )
            rx_bytes = sum(
                int(v) for k, v in current_map.items() if k.startswith("net.") and k.endswith(".rx.bytes") and v.isdigit()
            )
            tx_bytes = sum(
                int(v) for k, v in current_map.items() if k.startswith("net.") and k.endswith(".tx.bytes") and v.isdigit()
            )

            parsed_vms.append(
                RawVMCounters(
                    name=current_name,
                    state=state,
                    vcpus=vcpus,
                    memory_total_mb=round(mem_max_kb / 1024.0, 2),
                    memory_used_mb=round(mem_rss_kb / 1024.0, 2),
                    cpu_time_ns=cpu_time_ns,
                    disk_read_bytes=rd_bytes,
                    disk_write_bytes=wr_bytes,
                    net_rx_bytes=rx_bytes,
                    net_tx_bytes=tx_bytes,
                )
            )

        for line in domstats_text.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("Domain:"):
                flush_vm()
                current_name = line.split(":", 1)[1].strip().strip("'\"")
                current_map = {}
            elif current_name and "=" in line:
                k, v = line.split("=", 1)
                current_map[k.strip()] = v.strip()
        flush_vm()

        return RawHostCounters(
            hostname=hostname,
            cpu_cores=cores,
            cpu_busy_ticks=busy_ticks,
            cpu_total_ticks=total_ticks,
            memory_total_mb=mem_total,
            memory_used_mb=mem_used,
            vms=parsed_vms,
        )

    def open_graphics_socket(self, vm_name: str, protocol: str = "vnc"):
        vm = self.get_vm(vm_name)
        if vm["state"] != "running":
            raise InvalidStateTransitionError(
                f"La VM '{vm_name}' doit être démarrée pour ouvrir la console {protocol.upper()}."
            )
        port_key = "spice_port" if protocol == "spice" else "vnc_port"
        port = vm.get(port_key)
        if not port:
            raise DriverError(
                f"Aucun serveur {protocol.upper()} configuré pour la VM '{vm_name}'."
            )
        with self._lock:
            client = self._ensure_connected()
            transport = client.get_transport()
            if transport is None or not transport.is_active():
                raise HypervisorConnectionError(f"Transport SSH inactif pour ouvrir le tunnel {protocol.upper()}.")
            try:
                return transport.open_channel("direct-tcpip", ("127.0.0.1", int(port)), ("127.0.0.1", 0))
            except Exception as exc:
                raise DriverError(f"Impossible d'ouvrir le tunnel SSH vers {protocol.upper()} (port {port}): {exc}") from exc
