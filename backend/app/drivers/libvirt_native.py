"""Native libvirt-python hypervisor driver for deployment directly on Linux KVM hosts."""

from datetime import datetime, timezone
import json
import os
import platform
import socket
from xml.etree import ElementTree as ET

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


class LibvirtNativeDriver(HypervisorDriver):
    """Drives local KVM via python3-libvirt bindings (qemu:///system)."""

    driver_mode = "libvirt"

    def __init__(self, uri: str = "qemu:///system") -> None:
        self.uri = uri
        self._conn = None

    def _get_conn(self):
        try:
            import libvirt  # type: ignore
        except ImportError as exc:
            raise HypervisorConnectionError(
                "Le module 'libvirt-python' n'est pas installé sur cette machine. "
                "Utilisez KVM_DRIVER=ssh depuis Windows ou installez python3-libvirt sur l'hôte Linux KVM."
            ) from exc

        if self._conn is not None:
            try:
                if self._conn.isAlive():
                    return self._conn
            except Exception:
                self._conn = None

        try:
            self._conn = libvirt.open(self.uri)
            if self._conn is None:
                raise HypervisorConnectionError(f"Impossible d'ouvrir la connexion libvirt ({self.uri})")
            return self._conn
        except Exception as exc:
            raise HypervisorConnectionError(f"Connexion libvirt échouée ({self.uri}): {exc}") from exc

    @staticmethod
    def _state_name(state_code: int) -> str:
        mapping = {
            1: "running",
            2: "running",
            3: "paused",
            4: "shutting_down",
            5: "shutoff",
            6: "crashed",
            7: "suspended",
        }
        return mapping.get(state_code, "unknown")

    @staticmethod
    def _read_proc_mem_mb() -> tuple[int, int] | None:
        if not os.path.exists("/proc/meminfo"):
            return None
        total_kb, avail_kb = 0, 0
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    avail_kb = int(line.split()[1])
        if total_kb > 0:
            return total_kb // 1024, avail_kb // 1024
        return None

    def get_host_info(self) -> dict:
        conn = self._get_conn()
        info = conn.getInfo()  # [model, mem_mb, cpus, mhz, nodes, sockets, cores, threads]
        proc_mem = self._read_proc_mem_mb()
        total_mb = proc_mem[0] if proc_mem else info[1]
        free_mb = proc_mem[1] if proc_mem else (conn.getFreeMemory() // (1024 * 1024))
        vms = self.list_vms()
        uptime = 0
        if os.path.exists("/proc/uptime"):
            with open("/proc/uptime", encoding="utf-8") as fh:
                uptime = int(float(fh.read().split()[0]))
        return {
            "hostname": conn.getHostname(),
            "driver_mode": self.driver_mode,
            "libvirt_uri": self.uri,
            "hypervisor_version": f"libvirt {conn.getLibVersion()} / QEMU {conn.getVersion()}",
            "architecture": info[0],
            "cpu_model": platform.processor() or info[0],
            "cpu_cores": info[2],
            "memory_total_mb": total_mb,
            "memory_free_mb": free_mb,
            "uptime_seconds": uptime,
            "connected": True,
            "active_vms": sum(1 for v in vms if v["state"] == "running"),
            "total_vms": len(vms),
        }

    def list_vms(self) -> list[dict]:
        conn = self._get_conn()
        result = []
        for dom in conn.listAllDomains():
            state_code, _ = dom.state()
            parsed = parse_domain_xml(dom.XMLDesc(0))
            result.append(
                {
                    "name": dom.name(),
                    "uuid": dom.UUIDString(),
                    "state": self._state_name(state_code),
                    "vcpus": parsed["vcpus"],
                    "memory_mb": parsed["memory_mb"],
                    "autostart": bool(dom.autostart()),
                    "cpu_percent": 0.0,
                    "memory_percent": 0.0,
                    "networks": [i["network"] for i in parsed["interfaces"] if i["network"]],
                }
            )
        return result

    def _lookup_dom(self, name: str):
        conn = self._get_conn()
        try:
            return conn.lookupByName(name)
        except Exception as exc:
            raise ResourceNotFoundError(f"VM '{name}' introuvable.") from exc

    def get_vm(self, name: str) -> dict:
        dom = self._lookup_dom(name)
        state_code, _ = dom.state()
        parsed = parse_domain_xml(dom.XMLDesc(0))
        return {
            **parsed,
            "uuid": dom.UUIDString(),
            "state": self._state_name(state_code),
            "autostart": bool(dom.autostart()),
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
        conn = self._get_conn()
        if any(d.name() == name for d in conn.listAllDomains()):
            raise ResourceAlreadyExistsError(f"La VM '{name}' existe déjà.")
        if iso_path.strip() and not os.path.isfile(iso_path.strip()):
            raise ResourceNotFoundError(f"Fichier ISO introuvable sur l'hôte KVM : '{iso_path.strip()}'")
        vol = self.create_volume(pool_name, f"{name}.qcow2", disk_gb, "qcow2", backing_path=backing_image_path)
        domain_type = "kvm" if os.path.exists("/dev/kvm") else "qemu"
        xml_str = build_domain_xml(
            name=name,
            vcpus=vcpus,
            memory_mb=memory_mb,
            disk_path=vol["path"],
            network_name=network_name,
            iso_path=iso_path,
            description=description,
            domain_type=domain_type,
            graphics_type=graphics_type,
            keymap=keymap,
            cloud_init_iso_path=cloud_init_iso_path,
        )
        dom = conn.defineXML(xml_str)
        if autostart:
            dom.setAutostart(1)
        return self.get_vm(name)

    def start_vm(self, name: str) -> dict:
        dom = self._lookup_dom(name)
        if dom.isActive():
            raise InvalidStateTransitionError(f"La VM '{name}' est déjà active.")
        dom.create()
        return self.get_vm(name)

    def shutdown_vm(self, name: str) -> dict:
        dom = self._lookup_dom(name)
        if not dom.isActive():
            raise InvalidStateTransitionError(f"La VM '{name}' n'est pas en cours d'exécution.")
        dom.shutdown()
        return self.get_vm(name)

    def destroy_vm(self, name: str) -> dict:
        dom = self._lookup_dom(name)
        if not dom.isActive():
            raise InvalidStateTransitionError(f"La VM '{name}' est déjà arrêtée.")
        dom.destroy()
        return self.get_vm(name)

    def reboot_vm(self, name: str) -> dict:
        dom = self._lookup_dom(name)
        if not dom.isActive():
            raise InvalidStateTransitionError(f"La VM '{name}' doit être démarrée pour redémarrer.")
        dom.reboot(0)
        return self.get_vm(name)

    def suspend_vm(self, name: str) -> dict:
        dom = self._lookup_dom(name)
        dom.suspend()
        return self.get_vm(name)

    def resume_vm(self, name: str) -> dict:
        dom = self._lookup_dom(name)
        dom.resume()
        return self.get_vm(name)

    def delete_vm(self, name: str, *, delete_storage: bool = False) -> None:
        dom = self._lookup_dom(name)
        parsed = parse_domain_xml(dom.XMLDesc(0))
        if dom.isActive():
            dom.destroy()
        for snap in dom.listAllSnapshots():
            snap.delete(0)
        dom.undefine()
        if delete_storage:
            conn = self._get_conn()
            for disk in parsed["disks"]:
                src = disk.get("source", "")
                if not src:
                    continue
                is_cidata = src.lower().endswith("-cidata.iso")
                if (disk.get("device_type") == "cdrom" or src.lower().endswith(".iso")) and not is_cidata:
                    continue
                try:
                    vol = conn.storageVolLookupByPath(src)
                    vol.delete(0)
                except Exception:
                    pass

    def _require_shutoff_dom_xml(self, name: str):
        import libvirt  # type: ignore

        dom = self._lookup_dom(name)
        if dom.isActive():
            raise InvalidStateTransitionError(
                f"La VM '{name}' doit être arrêtée (shutoff) pour modifier son matériel ou la cloner."
            )
        return dom, dom.XMLDesc(libvirt.VIR_DOMAIN_XML_INACTIVE)

    def update_vm_resources(
        self, name: str, *, vcpus: int | None = None, memory_mb: int | None = None, autostart: bool | None = None
    ) -> dict:
        import libvirt  # type: ignore

        conn = self._get_conn()
        dom = self._lookup_dom(name)
        if vcpus is not None or memory_mb is not None:
            if dom.isActive():
                raise InvalidStateTransitionError(
                    f"Arrêtez la VM '{name}' avant de modifier ses vCPU ou sa RAM."
                )
            xml_str = dom.XMLDesc(libvirt.VIR_DOMAIN_XML_INACTIVE)
            updated_xml = update_domain_resources_xml(xml_str, vcpus=vcpus, memory_mb=memory_mb)
            dom = conn.defineXML(updated_xml)
        if autostart is not None:
            dom.setAutostart(1 if autostart else 0)
        return self.get_vm(name)

    def attach_disk(
        self, name: str, *, pool_name: str, vol_name: str = "", capacity_gb: int = 10, bus: str = "virtio"
    ) -> dict:
        conn = self._get_conn()
        _, xml_str = self._require_shutoff_dom_xml(name)
        parsed = parse_domain_xml(xml_str)
        existing_devs = [d["device"] for d in parsed["disks"]]
        device = next_free_disk_device(existing_devs, bus=bus)

        if vol_name.strip():
            pool = conn.storagePoolLookupByName(pool_name)
            vol = pool.storageVolLookupByName(vol_name.strip())
            disk_path = vol.path()
            fmt = "raw" if vol_name.strip().endswith(".img") else "qcow2"
        else:
            vol = self.create_volume(pool_name, f"{name}-{device}.qcow2", capacity_gb, "qcow2")
            disk_path = vol["path"]
            fmt = "qcow2"

        updated_xml = add_disk_to_domain_xml(xml_str, disk_path=disk_path, device=device, fmt=fmt, bus=bus)
        conn.defineXML(updated_xml)
        return self.get_vm(name)

    def detach_disk(self, name: str, device: str) -> dict:
        conn = self._get_conn()
        _, xml_str = self._require_shutoff_dom_xml(name)
        if device == "vda":
            raise InvalidStateTransitionError("Impossible de détacher le disque système principal (vda).")
        parsed = parse_domain_xml(xml_str)
        if not any(d["device"] == device and d.get("device_type", "disk") == "disk" for d in parsed["disks"]):
            raise ResourceNotFoundError(f"Disque '{device}' introuvable sur '{name}'.")
        updated_xml = remove_disk_from_domain_xml(xml_str, device)
        conn.defineXML(updated_xml)
        return self.get_vm(name)

    def set_cdrom(self, name: str, iso_path: str) -> dict:
        conn = self._get_conn()
        _, xml_str = self._require_shutoff_dom_xml(name)
        clean_iso = iso_path.strip()
        if clean_iso and not os.path.isfile(clean_iso):
            raise ResourceNotFoundError(f"Fichier ISO introuvable sur l'hôte KVM : '{clean_iso}'")
        updated_xml = set_cdrom_in_domain_xml(xml_str, clean_iso)
        conn.defineXML(updated_xml)
        return self.get_vm(name)

    def attach_interface(self, name: str, *, network_name: str, model: str = "virtio") -> dict:
        conn = self._get_conn()
        _, xml_str = self._require_shutoff_dom_xml(name)
        try:
            conn.networkLookupByName(network_name)
        except Exception as exc:
            raise ResourceNotFoundError(f"Réseau '{network_name}' introuvable.") from exc
        updated_xml = add_interface_to_domain_xml(xml_str, network_name=network_name, model=model)
        conn.defineXML(updated_xml)
        return self.get_vm(name)

    def detach_interface(self, name: str, mac: str) -> dict:
        conn = self._get_conn()
        _, xml_str = self._require_shutoff_dom_xml(name)
        parsed = parse_domain_xml(xml_str)
        if not any(i["mac"].lower() == mac.lower().strip() for i in parsed["interfaces"]):
            raise ResourceNotFoundError(f"Interface '{mac}' introuvable sur '{name}'.")
        updated_xml = remove_interface_from_domain_xml(xml_str, mac)
        conn.defineXML(updated_xml)
        return self.get_vm(name)

    def clone_vm(self, name: str, *, new_name: str, description: str = "", linked_clone: bool = True) -> dict:
        conn = self._get_conn()
        if any(d.name() == new_name for d in conn.listAllDomains()):
            raise ResourceAlreadyExistsError(f"La VM '{new_name}' existe déjà.")
        _, xml_str = self._require_shutoff_dom_xml(name)
        parsed = parse_domain_xml(xml_str)

        disk_map: dict[str, str] = {}
        created_vols = []
        try:
            idx = 0
            for disk in parsed["disks"]:
                if disk.get("device_type", "disk") != "disk" or not disk.get("source"):
                    continue
                src_path = disk["source"]
                src_vol = conn.storageVolLookupByPath(src_path)
                pool = src_vol.storagePoolLookupByVolume()
                pool_name = pool.name()
                vol_suffix = "" if idx == 0 else f"-{disk['device']}"
                target_vol = f"{new_name}{vol_suffix}.qcow2"
                idx += 1

                if linked_clone:
                    vol = self.create_volume(pool_name, target_vol, 0, "qcow2", backing_path=src_path)
                    disk_map[src_path] = vol["path"]
                    created_vols.append(conn.storageVolLookupByPath(vol["path"]))
                else:
                    src_cap_bytes = int(src_vol.info()[1])
                    clone_xml = build_volume_xml(target_vol, 0, "qcow2", capacity_bytes=src_cap_bytes)
                    new_vol = pool.createXMLFrom(clone_xml, src_vol, 0)
                    disk_map[src_path] = new_vol.path()
                    created_vols.append(new_vol)

            cloned_xml = build_cloned_domain_xml(
                xml_str,
                new_name=new_name,
                disk_path_map=disk_map,
                description=description or f"Clone de {name}",
            )
            conn.defineXML(cloned_xml)
        except Exception:
            for vol in created_vols:
                try:
                    vol.delete(0)
                except Exception:
                    pass
            raise
        return self.get_vm(new_name)

    def list_snapshots(self, vm_name: str) -> list[dict]:
        dom = self._lookup_dom(vm_name)
        current_name = ""
        try:
            current_name = dom.snapshotCurrent(0).getName()
        except Exception:
            pass
        snaps = []
        for snap in dom.listAllSnapshots():
            meta = parse_snapshot_xml(snap.getXMLDesc(0))
            created = meta["creation_time"]
            if created.isdigit():
                created = datetime.fromtimestamp(int(created), tz=timezone.utc).isoformat()
            snaps.append(
                {
                    "name": snap.getName(),
                    "state": meta["state"],
                    "created_at": created,
                    "description": meta["description"],
                    "is_current": snap.getName() == current_name,
                }
            )
        return snaps

    def create_snapshot(self, vm_name: str, snap_name: str, description: str = "", *, quiesce: bool = False) -> dict:
        dom = self._lookup_dom(vm_name)
        frozen = False
        if quiesce and dom.isActive():
            try:
                dom.fsFreeze()
                frozen = True
            except Exception as exc:
                raise DriverError(
                    f"Impossible de geler les systèmes de fichiers (fsfreeze) sur '{vm_name}' : le QEMU Guest Agent ne répond pas ({exc})."
                ) from exc
        try:
            snap = dom.snapshotCreateXML(build_snapshot_xml(snap_name, description), 0)
        finally:
            if frozen:
                try:
                    dom.fsThaw()
                except Exception:
                    pass
        meta = parse_snapshot_xml(snap.getXMLDesc(0))
        return {
            "name": snap.getName(),
            "state": meta["state"],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "description": description,
            "is_current": True,
        }

    def _qga_call(self, dom, payload: dict, timeout: int = 4) -> dict:
        try:
            import libvirt_qemu  # type: ignore
        except ImportError as exc:
            raise DriverError("Le module 'libvirt_qemu' est indisponible sur cet hyperviseur.") from exc
        raw = libvirt_qemu.qemuAgentCommand(dom, json.dumps(payload), timeout, 0)
        return json.loads(raw)

    def get_guest_agent_info(self, vm_name: str) -> dict:
        dom = self._lookup_dom(vm_name)
        state_code, _ = dom.state()
        state = self._state_name(state_code)
        if not dom.isActive():
            return build_unavailable_guest_info(
                vm_name,
                state,
                "La VM doit être démarrée pour contacter le QEMU Guest Agent.",
            )
        return collect_guest_agent_info(
            vm_name,
            state,
            lambda payload: self._qga_call(dom, payload, timeout=3),
        )

    def guest_exec(
        self, vm_name: str, *, path: str, args: list[str] | None = None, timeout_seconds: int = 15
    ) -> dict:
        dom = self._lookup_dom(vm_name)
        if not dom.isActive():
            raise InvalidStateTransitionError(
                f"La VM '{vm_name}' doit être démarrée pour exécuter une commande via le Guest Agent."
            )
        try:
            return run_guest_exec(
                vm_name,
                lambda payload: self._qga_call(dom, payload, timeout=5),
                path=path,
                args=args,
                timeout_seconds=timeout_seconds,
            )
        except DriverError:
            raise
        except Exception as exc:
            raise DriverError(f"Échec exécution Guest Agent sur '{vm_name}': {exc}") from exc

    def revert_snapshot(self, vm_name: str, snap_name: str) -> dict:
        dom = self._lookup_dom(vm_name)
        snap = dom.snapshotLookupByName(snap_name, 0)
        dom.revertToSnapshot(snap, 0)
        return self.get_vm(vm_name)

    def delete_snapshot(self, vm_name: str, snap_name: str) -> None:
        dom = self._lookup_dom(vm_name)
        snap = dom.snapshotLookupByName(snap_name, 0)
        snap.delete(0)

    def list_storage_pools(self) -> list[dict]:
        conn = self._get_conn()
        pools = []
        for pool in conn.listAllStoragePools():
            info = pool.info()  # [state, capacity, allocation, available]
            cap_gb = info[1] / (1024 ** 3)
            alloc_gb = info[2] / (1024 ** 3)
            avail_gb = info[3] / (1024 ** 3)
            pool_path = ""
            try:
                pool_path = ET.fromstring(pool.XMLDesc(0)).findtext("./target/path", default="")
            except Exception:
                pass
            volumes = []
            if pool.isActive():
                pool.refresh(0)
                for vol in pool.listAllVolumes():
                    vinfo = vol.info()
                    if vinfo[0] == 1:  # VIR_STORAGE_VOL_DIR
                        continue
                    vname = vol.name()
                    fmt = "qcow2" if vname.endswith(".qcow2") else ("iso" if vname.endswith(".iso") else "raw")
                    volumes.append(
                        {
                            "name": vname,
                            "path": vol.path(),
                            "format": fmt,
                            "capacity_gb": round(vinfo[1] / (1024 ** 3), 2),
                            "allocation_gb": round(vinfo[2] / (1024 ** 3), 2),
                        }
                    )
            pools.append(
                {
                    "name": pool.name(),
                    "state": "running" if pool.isActive() else "inactive",
                    "autostart": bool(pool.autostart()),
                    "path": pool_path,
                    "capacity_gb": round(cap_gb, 2),
                    "allocation_gb": round(alloc_gb, 2),
                    "available_gb": round(avail_gb, 2),
                    "usage_percent": round((alloc_gb / cap_gb) * 100, 1) if cap_gb > 0 else 0.0,
                    "volumes": volumes,
                }
            )
        return pools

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
        conn = self._get_conn()
        pool = conn.storagePoolLookupByName(pool_name)
        effective_bytes = capacity_bytes
        if backing_path.strip() and capacity_bytes is None:
            try:
                bvol = conn.storageVolLookupByPath(backing_path.strip())
                backing_bytes = int(bvol.info()[1])
                if int(capacity_gb) * (1024 ** 3) < backing_bytes:
                    effective_bytes = backing_bytes
            except Exception:
                pass
        vol = pool.createXML(
            build_volume_xml(vol_name, capacity_gb, fmt, capacity_bytes=effective_bytes, backing_path=backing_path), 0
        )
        return {
            "name": vol.name(),
            "path": vol.path(),
            "format": fmt,
            "capacity_gb": float(capacity_gb),
            "allocation_gb": 0.0,
        }

    def ensure_base_image(self, pool_name: str, vol_name: str, source_url: str) -> dict:
        import subprocess
        import tempfile
        import urllib.request

        conn = self._get_conn()
        pool = conn.storagePoolLookupByName(pool_name)
        pool.refresh(0)
        try:
            existing = pool.storageVolLookupByName(vol_name)
            return {"name": vol_name, "path": existing.path(), "cached": True}
        except Exception:
            pass

        with tempfile.NamedTemporaryFile(suffix=".qcow2") as tmp:
            urllib.request.urlretrieve(source_url, tmp.name)
            size_bytes = os.path.getsize(tmp.name)
            vol = self.create_volume(pool_name, vol_name, 0, "qcow2", capacity_bytes=size_bytes)
            subprocess.run(["virsh", "-c", self.uri, "vol-upload", vol_name, tmp.name, "--pool", pool_name], check=True)
            return {"name": vol_name, "path": vol["path"], "cached": False}

    def create_cloud_init_iso(self, pool_name: str, iso_name: str, user_data: str, meta_data: str) -> dict:
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            ud = os.path.join(tmpdir, "user-data")
            md = os.path.join(tmpdir, "meta-data")
            iso_out = os.path.join(tmpdir, "seed.iso")
            with open(ud, "w", encoding="utf-8") as fh:
                fh.write(user_data)
            with open(md, "w", encoding="utf-8") as fh:
                fh.write(meta_data)
            subprocess.run(["genisoimage", "-output", iso_out, "-volid", "cidata", "-joliet", "-rock", ud, md], check=True)
            size_bytes = os.path.getsize(iso_out)
            vol = self.create_volume(pool_name, iso_name, 0, "raw", capacity_bytes=size_bytes)
            subprocess.run(["virsh", "-c", self.uri, "vol-upload", iso_name, iso_out, "--pool", pool_name], check=True)
            return {"name": iso_name, "path": vol["path"]}

    def delete_volume(self, pool_name: str, vol_name: str) -> None:
        conn = self._get_conn()
        pool = conn.storagePoolLookupByName(pool_name)
        vol = pool.storageVolLookupByName(vol_name)
        vol.delete(0)

    def list_networks(self) -> list[dict]:
        conn = self._get_conn()
        nets = []
        for net in conn.listAllNetworks():
            parsed = parse_network_xml(net.XMLDesc(0))
            leases = []
            if net.isActive():
                try:
                    for lease in net.DHCPLeases():
                        leases.append(
                            {
                                "mac": lease.get("mac", ""),
                                "ip_address": lease.get("ipaddr", ""),
                                "hostname": lease.get("hostname") or "",
                                "expiry_time": str(lease.get("expirytime", "")),
                            }
                        )
                except Exception:
                    pass
            nets.append(
                {
                    "name": net.name(),
                    "uuid": net.UUIDString(),
                    "active": bool(net.isActive()),
                    "autostart": bool(net.autostart()),
                    "persistent": bool(net.isPersistent()),
                    "bridge": parsed["bridge"],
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
        conn = self._get_conn()
        xml_str = build_network_xml(
            name=name,
            forward_mode=forward_mode,
            bridge_name=bridge_name,
            subnet_ip=subnet_ip,
            netmask=netmask,
            dhcp_start=dhcp_start,
            dhcp_end=dhcp_end,
        )
        net = conn.networkDefineXML(xml_str)
        net.create()
        if autostart:
            net.setAutostart(1)
        return next(n for n in self.list_networks() if n["name"] == name)

    def start_network(self, name: str) -> dict:
        conn = self._get_conn()
        net = conn.networkLookupByName(name)
        net.create()
        return next(n for n in self.list_networks() if n["name"] == name)

    def stop_network(self, name: str) -> dict:
        conn = self._get_conn()
        net = conn.networkLookupByName(name)
        net.destroy()
        return next(n for n in self.list_networks() if n["name"] == name)

    def delete_network(self, name: str) -> None:
        conn = self._get_conn()
        net = conn.networkLookupByName(name)
        if net.isActive():
            net.destroy()
        net.undefine()

    def collect_raw_stats(self) -> RawHostCounters:
        conn = self._get_conn()
        info = conn.getInfo()
        proc_mem = self._read_proc_mem_mb()
        total_mb = float(proc_mem[0]) if proc_mem else float(info[1])
        free_mb = float(proc_mem[1]) if proc_mem else (conn.getFreeMemory() / (1024 * 1024))
        cpu_stats = conn.getCPUStats(-1, 0)
        busy = int(cpu_stats.get("kernel", 0) + cpu_stats.get("user", 0))
        total_ticks = busy + int(cpu_stats.get("idle", 0) + cpu_stats.get("iowait", 0))

        vms = []
        for dom, stats in conn.getAllDomainStats(0, 0):
            state_code, _ = dom.state()
            state = self._state_name(state_code)
            vcpus = int(stats.get("vcpu.current", 1))
            mem_max_mb = float(stats.get("balloon.maximum", 0)) / 1024.0
            mem_rss_mb = float(stats.get("balloon.rss", 0)) / 1024.0
            cpu_ns = int(stats.get("cpu.time", 0))
            rd = sum(int(v) for k, v in stats.items() if k.startswith("block.") and k.endswith(".rd.bytes"))
            wr = sum(int(v) for k, v in stats.items() if k.startswith("block.") and k.endswith(".wr.bytes"))
            rx = sum(int(v) for k, v in stats.items() if k.startswith("net.") and k.endswith(".rx.bytes"))
            tx = sum(int(v) for k, v in stats.items() if k.startswith("net.") and k.endswith(".tx.bytes"))
            vms.append(
                RawVMCounters(
                    name=dom.name(),
                    state=state,
                    vcpus=vcpus,
                    memory_total_mb=mem_max_mb,
                    memory_used_mb=mem_rss_mb,
                    cpu_time_ns=cpu_ns,
                    disk_read_bytes=rd,
                    disk_write_bytes=wr,
                    net_rx_bytes=rx,
                    net_tx_bytes=tx,
                )
            )
        return RawHostCounters(
            hostname=conn.getHostname(),
            cpu_cores=info[2],
            cpu_busy_ticks=busy,
            cpu_total_ticks=total_ticks,
            memory_total_mb=total_mb,
            memory_used_mb=max(0.0, total_mb - free_mb),
            vms=vms,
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
            raise DriverError(f"Aucun serveur {protocol.upper()} configuré pour la VM '{vm_name}'.")
        return socket.create_connection(("127.0.0.1", int(port)), timeout=5)
