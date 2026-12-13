"""Libvirt XML builders and parsers for domains, networks, volumes, and snapshots."""

from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape


def build_volume_xml(
    name: str,
    capacity_gb: int = 0,
    fmt: str = "qcow2",
    *,
    capacity_bytes: int | None = None,
    backing_path: str = "",
    backing_fmt: str = "qcow2",
) -> str:
    """Build a libvirt storage volume XML definition (optionally backed by a base image)."""
    safe_name = escape(name)
    safe_fmt = escape(fmt)
    cap_xml = (
        f"  <capacity unit='bytes'>{int(capacity_bytes)}</capacity>"
        if capacity_bytes is not None
        else f"  <capacity unit='G'>{int(capacity_gb)}</capacity>"
    )
    backing_xml = ""
    if backing_path.strip():
        backing_xml = f"""
  <backingStore>
    <path>{escape(backing_path.strip())}</path>
    <format type='{escape(backing_fmt)}'/>
  </backingStore>"""

    return f"""<volume type='file'>
  <name>{safe_name}</name>
{cap_xml}
  <allocation unit='bytes'>0</allocation>
  <target>
    <format type='{safe_fmt}'/>
  </target>{backing_xml}
</volume>
"""


def build_domain_xml(
    *,
    name: str,
    vcpus: int,
    memory_mb: int,
    disk_path: str,
    network_name: str = "default",
    iso_path: str = "",
    description: str = "",
    arch: str = "x86_64",
    domain_type: str = "kvm",
    graphics_type: str = "both",
    keymap: str = "fr",
    cloud_init_iso_path: str = "",
) -> str:
    """Build a KVM/QEMU libvirt domain XML definition."""
    safe_name = escape(name)
    safe_desc = escape(description)
    safe_disk = escape(disk_path)
    safe_net = escape(network_name)
    safe_keymap = escape(keymap or "fr")
    safe_domain_type = "kvm" if domain_type == "kvm" else "qemu"
    cpu_xml = (
        "<cpu mode='host-passthrough'/>"
        if safe_domain_type == "kvm"
        else "<cpu mode='custom' match='exact' check='none'><model fallback='forbid'>qemu64</model></cpu>"
    )
    memory_kib = int(memory_mb) * 1024

    cdrom_blocks = []
    boot_order = "<boot dev='hd'/>"
    if iso_path.strip():
        safe_iso = escape(iso_path.strip())
        boot_order = "<boot dev='cdrom'/>\n    <boot dev='hd'/>"
        cdrom_blocks.append(f"""
    <disk type='file' device='cdrom'>
      <driver name='qemu' type='raw'/>
      <source file='{safe_iso}'/>
      <target dev='sda' bus='sata'/>
      <readonly/>
    </disk>""")
    if cloud_init_iso_path.strip():
        safe_ci = escape(cloud_init_iso_path.strip())
        cdrom_blocks.append(f"""
    <disk type='file' device='cdrom'>
      <driver name='qemu' type='raw'/>
      <source file='{safe_ci}'/>
      <target dev='sdb' bus='sata'/>
      <readonly/>
    </disk>""")
    cdrom_block = "".join(cdrom_blocks)

    graphics_blocks = []
    if graphics_type in ("vnc", "both"):
        graphics_blocks.append(
            f"    <graphics type='vnc' port='-1' autoport='yes' listen='127.0.0.1' keymap='{safe_keymap}'/>"
        )
    if graphics_type in ("spice", "both"):
        graphics_blocks.append(
            f"    <graphics type='spice' port='-1' autoport='yes' listen='127.0.0.1' keymap='{safe_keymap}'/>"
        )
        graphics_blocks.append(
            "    <channel type='spicevmc'>\n      <target type='virtio' name='com.redhat.spice.0'/>\n    </channel>"
        )
    if not graphics_blocks:
        graphics_blocks.append(
            f"    <graphics type='vnc' port='-1' autoport='yes' listen='127.0.0.1' keymap='{safe_keymap}'/>"
        )
    graphics_xml = "\n".join(graphics_blocks)
    video_model = "qxl" if graphics_type in ("spice", "both") else "virtio"

    return f"""<domain type='{safe_domain_type}'>
  <name>{safe_name}</name>
  <description>{safe_desc}</description>
  <memory unit='KiB'>{memory_kib}</memory>
  <currentMemory unit='KiB'>{memory_kib}</currentMemory>
  <vcpu placement='static'>{int(vcpus)}</vcpu>
  <os>
    <type arch='{escape(arch)}' machine='q35'>hvm</type>
    {boot_order}
  </os>
  <features>
    <acpi/>
    <apic/>
  </features>
  {cpu_xml}
  <clock offset='utc'/>
  <on_poweroff>destroy</on_poweroff>
  <on_reboot>restart</on_reboot>
  <on_crash>destroy</on_crash>
  <devices>
    <emulator>/usr/bin/qemu-system-x86_64</emulator>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2' discard='unmap'/>
      <source file='{safe_disk}'/>
      <target dev='vda' bus='virtio'/>
    </disk>{cdrom_block}
    <interface type='network'>
      <source network='{safe_net}'/>
      <model type='virtio'/>
    </interface>
    <channel type='unix'>
      <target type='virtio' name='org.qemu.guest_agent.0'/>
    </channel>
    <serial type='pty'>
      <target port='0'/>
    </serial>
    <console type='pty'>
      <target type='serial' port='0'/>
    </console>
    <input type='tablet' bus='usb'/>
{graphics_xml}
    <video>
      <model type='{video_model}'/>
    </video>
    <memballoon model='virtio'/>
  </devices>
</domain>
"""


def build_network_xml(
    *,
    name: str,
    forward_mode: str = "nat",
    bridge_name: str = "",
    subnet_ip: str = "192.168.150.1",
    netmask: str = "255.255.255.0",
    dhcp_start: str = "192.168.150.10",
    dhcp_end: str = "192.168.150.250",
) -> str:
    """Build a libvirt virtual network XML definition."""
    safe_name = escape(name)
    forward_xml = f"  <forward mode='{escape(forward_mode)}'/>\n" if forward_mode != "isolated" else ""
    bridge_attr = f" name='{escape(bridge_name)}'" if bridge_name.strip() else ""
    return f"""<network>
  <name>{safe_name}</name>
{forward_xml}  <bridge{bridge_attr} stp='on' delay='0'/>
  <ip address='{escape(subnet_ip)}' netmask='{escape(netmask)}'>
    <dhcp>
      <range start='{escape(dhcp_start)}' end='{escape(dhcp_end)}'/>
    </dhcp>
  </ip>
</network>
"""


def build_snapshot_xml(name: str, description: str = "") -> str:
    """Build a libvirt domain snapshot XML definition."""
    return f"""<domainsnapshot>
  <name>{escape(name)}</name>
  <description>{escape(description)}</description>
</domainsnapshot>
"""


def parse_domain_xml(xml_str: str) -> dict:
    """Extract structured VM attributes from a libvirt domain XML string."""
    root = ET.fromstring(xml_str)
    name = root.findtext("name", default="")
    uuid = root.findtext("uuid", default="")
    description = root.findtext("description", default="")
    os_type_el = root.find("./os/type")
    os_type = os_type_el.text if os_type_el is not None and os_type_el.text else "hvm"
    arch = os_type_el.get("arch", "x86_64") if os_type_el is not None else "x86_64"

    vcpu_text = root.findtext("vcpu", default="1")
    vcpus = int(vcpu_text) if vcpu_text.isdigit() else 1

    mem_el = root.find("memory")
    memory_mb = 0
    if mem_el is not None and mem_el.text and mem_el.text.isdigit():
        raw_mem = int(mem_el.text)
        unit = (mem_el.get("unit") or "KiB").lower()
        if unit in ("kib", "k"):
            memory_mb = max(1, raw_mem // 1024)
        elif unit in ("mib", "m"):
            memory_mb = raw_mem
        elif unit in ("gib", "g"):
            memory_mb = raw_mem * 1024
        else:
            memory_mb = max(1, raw_mem // (1024 * 1024))

    disks = []
    for disk_el in root.findall("./devices/disk"):
        device_type = disk_el.get("device", "disk")
        if device_type not in ("disk", "cdrom"):
            continue
        source_el = disk_el.find("source")
        target_el = disk_el.find("target")
        driver_el = disk_el.find("driver")
        source = ""
        if source_el is not None:
            source = source_el.get("file") or source_el.get("dev") or ""
        disks.append(
            {
                "device": target_el.get("dev", "vda") if target_el is not None else "vda",
                "device_type": device_type,
                "source": source,
                "format": driver_el.get("type", "qcow2") if driver_el is not None else "qcow2",
                "bus": target_el.get("bus", "virtio") if target_el is not None else "virtio",
            }
        )

    interfaces = []
    for iface_el in root.findall("./devices/interface"):
        mac_el = iface_el.find("mac")
        source_el = iface_el.find("source")
        model_el = iface_el.find("model")
        net_name = ""
        if source_el is not None:
            net_name = source_el.get("network") or source_el.get("bridge") or ""
        interfaces.append(
            {
                "mac": mac_el.get("address", "") if mac_el is not None else "",
                "network": net_name,
                "model": model_el.get("type", "virtio") if model_el is not None else "virtio",
                "ip_address": None,
            }
        )

    vnc_port = None
    spice_port = None
    for gfx in root.findall("./devices/graphics"):
        gfx_type = gfx.get("type", "")
        port_str = gfx.get("port", "")
        if port_str.isdigit() and int(port_str) > 0:
            if gfx_type == "vnc":
                vnc_port = int(port_str)
            elif gfx_type == "spice":
                spice_port = int(port_str)

    return {
        "name": name,
        "uuid": uuid,
        "description": description,
        "os_type": os_type,
        "architecture": arch,
        "vcpus": vcpus,
        "memory_mb": memory_mb,
        "disks": disks,
        "interfaces": interfaces,
        "vnc_port": vnc_port,
        "spice_port": spice_port,
        "xml": xml_str,
    }


def parse_network_xml(xml_str: str) -> dict:
    """Extract bridge, forward mode, subnet, and DHCP range from a network XML."""
    root = ET.fromstring(xml_str)
    name = root.findtext("name", default="")
    uuid = root.findtext("uuid", default="")
    forward_el = root.find("forward")
    forward_mode = forward_el.get("mode", "nat") if forward_el is not None else "isolated"
    bridge_el = root.find("bridge")
    bridge = bridge_el.get("name", "") if bridge_el is not None else ""
    ip_el = root.find("ip")
    cidr = ""
    dhcp_start = ""
    dhcp_end = ""
    if ip_el is not None:
        addr = ip_el.get("address", "")
        mask = ip_el.get("netmask", "")
        prefix = ip_el.get("prefix", "")
        if addr and prefix:
            cidr = f"{addr}/{prefix}"
        elif addr and mask:
            cidr = f"{addr} ({mask})"
        range_el = ip_el.find("./dhcp/range")
        if range_el is not None:
            dhcp_start = range_el.get("start", "")
            dhcp_end = range_el.get("end", "")
    return {
        "name": name,
        "uuid": uuid,
        "bridge": bridge,
        "forward_mode": forward_mode,
        "cidr": cidr,
        "dhcp_start": dhcp_start,
        "dhcp_end": dhcp_end,
    }


def parse_snapshot_xml(xml_str: str) -> dict:
    """Extract snapshot metadata from snapshot XML."""
    root = ET.fromstring(xml_str)
    return {
        "name": root.findtext("name", default=""),
        "state": root.findtext("state", default="unknown"),
        "description": root.findtext("description", default=""),
        "creation_time": root.findtext("creationTime", default=""),
    }


def next_free_disk_device(existing_devices: list[str], bus: str = "virtio") -> str:
    """Compute the next unused block device name (e.g. vdb, vdc or sdb, sdc)."""
    prefix = "vd" if bus == "virtio" else "sd"
    used = set(existing_devices)
    for idx in range(1, 26):  # b..z (keep vda/sda for primary/cdrom)
        candidate = f"{prefix}{chr(97 + idx)}"
        if candidate not in used:
            return candidate
    raise ValueError("Aucun nom de périphérique disque disponible.")


def update_domain_resources_xml(xml_str: str, *, vcpus: int | None = None, memory_mb: int | None = None) -> str:
    """Return updated domain XML with modified vCPU count and/or memory size."""
    root = ET.fromstring(xml_str)
    if vcpus is not None:
        vcpu_el = root.find("vcpu")
        if vcpu_el is None:
            vcpu_el = ET.SubElement(root, "vcpu", {"placement": "static"})
        vcpu_el.text = str(int(vcpus))
    if memory_mb is not None:
        kib = str(int(memory_mb) * 1024)
        for tag in ("memory", "currentMemory"):
            el = root.find(tag)
            if el is None:
                el = ET.SubElement(root, tag)
            el.set("unit", "KiB")
            el.text = kib
    return ET.tostring(root, encoding="unicode")


def add_disk_to_domain_xml(
    xml_str: str, *, disk_path: str, device: str, fmt: str = "qcow2", bus: str = "virtio"
) -> str:
    """Attach a file-backed disk device to the domain XML."""
    root = ET.fromstring(xml_str)
    devices_el = root.find("devices")
    if devices_el is None:
        devices_el = ET.SubElement(root, "devices")
    disk_el = ET.SubElement(devices_el, "disk", {"type": "file", "device": "disk"})
    ET.SubElement(disk_el, "driver", {"name": "qemu", "type": fmt, "discard": "unmap"})
    ET.SubElement(disk_el, "source", {"file": disk_path})
    ET.SubElement(disk_el, "target", {"dev": device, "bus": bus})
    return ET.tostring(root, encoding="unicode")


def remove_disk_from_domain_xml(xml_str: str, device: str) -> str:
    """Remove a non-primary disk matching the target device name from the domain XML."""
    root = ET.fromstring(xml_str)
    devices_el = root.find("devices")
    if devices_el is None:
        return xml_str
    for disk_el in list(devices_el.findall("disk")):
        target_el = disk_el.find("target")
        if target_el is not None and target_el.get("dev") == device:
            devices_el.remove(disk_el)
    return ET.tostring(root, encoding="unicode")


def set_cdrom_in_domain_xml(xml_str: str, iso_path: str) -> str:
    """Mount or eject an ISO on the domain's primary CD-ROM (dev='sda')."""
    root = ET.fromstring(xml_str)
    devices_el = root.find("devices")
    if devices_el is None:
        devices_el = ET.SubElement(root, "devices")

    cdrom_el = None
    for disk_el in devices_el.findall("disk"):
        if disk_el.get("device") == "cdrom":
            target_el = disk_el.find("target")
            if target_el is not None and target_el.get("dev") == "sda":
                cdrom_el = disk_el
                break
            if cdrom_el is None:
                cdrom_el = disk_el

    clean_iso = iso_path.strip()
    if cdrom_el is None:
        if not clean_iso:
            return xml_str
        cdrom_el = ET.SubElement(devices_el, "disk", {"type": "file", "device": "cdrom"})
        ET.SubElement(cdrom_el, "driver", {"name": "qemu", "type": "raw"})
        ET.SubElement(cdrom_el, "source", {"file": clean_iso})
        ET.SubElement(cdrom_el, "target", {"dev": "sda", "bus": "sata"})
        ET.SubElement(cdrom_el, "readonly")
    else:
        source_el = cdrom_el.find("source")
        if clean_iso:
            if source_el is None:
                source_el = ET.SubElement(cdrom_el, "source")
            source_el.set("file", clean_iso)
        elif source_el is not None:
            cdrom_el.remove(source_el)

    return ET.tostring(root, encoding="unicode")


def add_interface_to_domain_xml(xml_str: str, *, network_name: str, model: str = "virtio") -> str:
    """Attach a new virtual network interface (libvirt generates a unique MAC)."""
    root = ET.fromstring(xml_str)
    devices_el = root.find("devices")
    if devices_el is None:
        devices_el = ET.SubElement(root, "devices")
    iface_el = ET.SubElement(devices_el, "interface", {"type": "network"})
    ET.SubElement(iface_el, "source", {"network": network_name})
    ET.SubElement(iface_el, "model", {"type": model})
    return ET.tostring(root, encoding="unicode")


def remove_interface_from_domain_xml(xml_str: str, mac: str) -> str:
    """Detach a virtual network interface matching the given MAC address."""
    root = ET.fromstring(xml_str)
    devices_el = root.find("devices")
    if devices_el is None:
        return xml_str
    target_mac = mac.lower().strip()
    for iface_el in list(devices_el.findall("interface")):
        mac_el = iface_el.find("mac")
        if mac_el is not None and mac_el.get("address", "").lower() == target_mac:
            devices_el.remove(iface_el)
    return ET.tostring(root, encoding="unicode")


def build_cloned_domain_xml(
    xml_str: str, *, new_name: str, disk_path_map: dict[str, str], description: str = ""
) -> str:
    """Transform a source domain XML into a fresh clone definition with new name, UUID, disks, and MACs."""
    root = ET.fromstring(xml_str)
    name_el = root.find("name")
    if name_el is not None:
        name_el.text = new_name
    uuid_el = root.find("uuid")
    if uuid_el is not None:
        root.remove(uuid_el)
    if description:
        desc_el = root.find("description")
        if desc_el is None:
            desc_el = ET.SubElement(root, "description")
        desc_el.text = description

    for disk_el in root.findall("./devices/disk"):
        if disk_el.get("device") == "disk":
            src_el = disk_el.find("source")
            if src_el is not None:
                old_path = src_el.get("file", "")
                if old_path in disk_path_map:
                    src_el.set("file", disk_path_map[old_path])
        elif disk_el.get("device") == "cdrom":
            src_el = disk_el.find("source")
            if src_el is not None and src_el.get("file", "").lower().endswith("-cidata.iso"):
                disk_el.remove(src_el)

    for iface_el in root.findall("./devices/interface"):
        mac_el = iface_el.find("mac")
        if mac_el is not None:
            iface_el.remove(mac_el)

    return ET.tostring(root, encoding="unicode")
