"""Extend the current native driver without duplicating its VM lifecycle."""
from ..drivers.libvirt_native import LibvirtNativeDriver
from .locking import mutation_lock


class InfrastructureNativeDriver(LibvirtNativeDriver):
    def create_vm(self, **kwargs):
        with mutation_lock():
            return self._create_with_seed(**kwargs)

    def _create_with_seed(self, **kwargs):
        result = super().create_vm(**kwargs)
        if kwargs.get("cloud_init_iso_path"):
            from .service import InfrastructureService
            try:
                # A VirtIO seed works with cloud kernels that omit SATA/CD-ROM.
                InfrastructureService(self, None).seed_network(kwargs["name"])
            except Exception:
                self.delete_vm(kwargs["name"], delete_storage=True)
                raise
            result = self.get_vm(kwargs["name"])
        return result

    def attach_disk(self, name, *, pool_name, vol_name="", capacity_gb=10, bus="virtio"):
        from .schemas import DiskSpec
        from .service import InfrastructureService
        with mutation_lock():
            InfrastructureService(self, None).attach_disk(
                name, DiskSpec(pool=pool_name, volume=vol_name, capacity_gb=capacity_gb, bus=bus))
            return self.get_vm(name)

    def detach_disk(self, name, device):
        from .service import InfrastructureService
        with mutation_lock():
            InfrastructureService(self, None).detach_disk(name, device)
            return self.get_vm(name)

    def delete_volume(self, pool_name, vol_name):
        from .storage_safety import assert_volume_unused
        with mutation_lock():
            vol = self._get_conn().storagePoolLookupByName(pool_name).storageVolLookupByName(vol_name)
            assert_volume_unused(self._get_conn(), vol.path())
            vol.delete(0)

    def stop_network(self, name):
        from .service import InfrastructureService
        with mutation_lock():
            InfrastructureService(self, None).network_action(name, "stop")
            return next(n for n in self.list_networks() if n["name"] == name)

    def delete_network(self, name):
        from .service import InfrastructureService
        with mutation_lock():
            InfrastructureService(self, None).network_action(name, "delete")

    def clone_vm(self, name, *, new_name, description="", linked_clone=True):
        from pathlib import Path
        from xml.etree import ElementTree as ET
        from ..drivers.xml_builder import build_cloned_domain_xml, build_volume_xml
        from ..drivers.base import ResourceAlreadyExistsError
        with mutation_lock():
            conn = self._get_conn()
            if any(d.name() == new_name for d in conn.listAllDomains()):
                raise ResourceAlreadyExistsError(f"The VM '{new_name}' already exists.")
            _, xml = self._require_shutoff_dom_xml(name)
            root = ET.fromstring(xml)
            devices = root.find("devices")
            # Provisioning disks are instance metadata, and must not become
            # linked guest data volumes in a clone.
            for disk in list(devices.findall("disk")):
                source = disk.find("source")
                path = source.get("file", "") if source is not None else ""
                if path.endswith("-cidata.iso") or "-network-" in Path(path).name:
                    devices.remove(disk)
            mapping, formats, created = {}, {}, []
            clone = None
            try:
                for index, disk in enumerate(devices.findall("disk")):
                    if disk.get("device") != "disk" or disk.find("readonly") is not None:
                        continue
                    src = conn.storageVolLookupByPath(disk.find("source").get("file"))
                    pool = src.storagePoolLookupByVolume()
                    source_format = ET.fromstring(src.XMLDesc(0)).find("./target/format").get("type")
                    fmt = "qcow2" if linked_clone else source_format
                    suffix = "" if not mapping else "-" + disk.find("target").get("dev")
                    filename = new_name + suffix + (".qcow2" if fmt == "qcow2" else ".img")
                    volume_xml = build_volume_xml(
                        filename, 0, fmt, capacity_bytes=int(src.info()[1]),
                        backing_path=src.path() if linked_clone else "", backing_fmt=source_format)
                    vol = pool.createXML(volume_xml, 0) if linked_clone else pool.createXMLFrom(volume_xml, src, 0)
                    created.append(vol)
                    mapping[src.path()] = vol.path()
                    formats[vol.path()] = fmt
                xml = build_cloned_domain_xml(ET.tostring(root, encoding="unicode"), new_name=new_name,
                                              disk_path_map=mapping, description=description)
                cloned_root = ET.fromstring(xml)
                for disk in cloned_root.findall("./devices/disk"):
                    source = disk.find("source")
                    if source is not None and source.get("file") in formats:
                        disk.find("driver").set("type", formats[source.get("file")])
                clone = conn.defineXML(ET.tostring(cloned_root, encoding="unicode"))
                return self.get_vm(new_name)
            except Exception:
                if clone is not None:
                    clone.undefine()
                for vol in reversed(created):
                    vol.delete(0)
                raise
