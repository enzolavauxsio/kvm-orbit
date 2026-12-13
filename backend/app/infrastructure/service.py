"""Libvirt-backed infrastructure operations used by the management workspace."""
import base64
import ipaddress
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
import uuid
from xml.etree import ElementTree as ET

from ..drivers.base import DriverError, InvalidStateTransitionError, ResourceNotFoundError
from ..drivers.xml_builder import add_disk_to_domain_xml, next_free_disk_device
from .models import InfrastructureRecord
from .schemas import NetworkSpec, Reservation
from .storage_safety import assert_pool_mounted, assert_volume_unused
from .user_data import normalize_user_data

HELPER = "/usr/local/sbin/kvm-orbit-network"
GiB = 1024 ** 3


def helper(action, **payload):
    if not Path(HELPER).is_file():
        raise DriverError("The host network helper has not been installed.")
    result = subprocess.run(
        ["sudo", "-n", HELPER], input=json.dumps({"action": action, **payload}),
        text=True, capture_output=True, timeout=100,
    )
    if result.returncode:
        raise DriverError(result.stderr.strip()[:500] or "Host network operation failed.")
    return json.loads(result.stdout)


def get_record(db, key, default=None):
    if db is None:
        return default
    row = db.get(InfrastructureRecord, key)
    return json.loads(row.value_json) if row else default


def put_record(db, key, kind, value):
    if db is None:
        return
    row = db.get(InfrastructureRecord, key)
    if row is None:
        row = InfrastructureRecord(key=key, kind=kind, value_json="{}")
        db.add(row)
    row.value_json = json.dumps(value)
    db.commit()


def host_interfaces():
    result = subprocess.run(["ip", "-j", "address"], capture_output=True, text=True, check=True, timeout=10)
    devices = json.loads(result.stdout)
    for device in devices:
        device["is_bridge"] = Path("/sys/class/net", device["ifname"], "bridge").is_dir()
        device["is_physical"] = Path("/sys/class/net", device["ifname"], "device").exists()
    return devices


def network_xml(spec, network_uuid=None):
    root = ET.Element("network")
    ET.SubElement(root, "name").text = spec.name
    if network_uuid:
        ET.SubElement(root, "uuid").text = network_uuid
    if spec.mode == "direct":
        forward = ET.SubElement(root, "forward", mode=spec.direct_mode)
        ET.SubElement(forward, "interface", dev=spec.uplink)
    elif spec.mode == "bridge":
        ET.SubElement(root, "forward", mode="bridge")
        ET.SubElement(root, "bridge", name=spec.bridge)
    else:
        if spec.mode != "isolated":
            attrs = {"mode": spec.mode}
            if spec.uplink:
                attrs["dev"] = spec.uplink
            ET.SubElement(root, "forward", **attrs)
        bridge = {"stp": "on", "delay": "0"}
        if spec.bridge:
            bridge["name"] = spec.bridge
        ET.SubElement(root, "bridge", **bridge)
        address = ipaddress.IPv4Interface(spec.cidr)
        ip = ET.SubElement(root, "ip", address=str(address.ip), netmask=str(address.netmask))
        if spec.dhcp:
            dhcp = ET.SubElement(ip, "dhcp")
            ET.SubElement(dhcp, "range", start=spec.dhcp_start, end=spec.dhcp_end)
            for reservation in spec.reservations:
                attrs = {"mac": reservation.mac, "ip": reservation.ip}
                if reservation.hostname:
                    attrs["name"] = reservation.hostname
                ET.SubElement(dhcp, "host", **attrs)
        if spec.dns_forwarders:
            dns = ET.SubElement(root, "dns")
            for address in spec.dns_forwarders:
                ET.SubElement(dns, "forwarder", addr=address)
    return ET.tostring(root, encoding="unicode")


def network_spec(root, autostart=True):
    forward = root.find("forward")
    mode = forward.get("mode") if forward is not None else "isolated"
    uplink = forward.get("dev", "") if forward is not None else ""
    if forward is not None and forward.find("interface") is not None:
        mode = "direct"
        uplink = forward.find("interface").get("dev", "")
    bridge = root.find("bridge")
    ip = root.find("ip")
    dhcp_range = root.find("./ip/dhcp/range")
    cidr = "10.40.0.1/24"
    if ip is not None:
        cidr = str(ipaddress.ip_interface(ip.get("address") + "/" + (ip.get("prefix") or ip.get("netmask", "24"))))
    return {
        "name": root.findtext("name"), "mode": mode,
        "direct_mode": forward.get("mode", "bridge") if mode == "direct" else "bridge",
        "bridge": bridge.get("name", "") if bridge is not None else "",
        "uplink": uplink, "cidr": cidr,
        "dhcp": dhcp_range is not None,
        "dhcp_start": dhcp_range.get("start", "") if dhcp_range is not None else "",
        "dhcp_end": dhcp_range.get("end", "") if dhcp_range is not None else "",
        "reservations": [
            {"mac": h.get("mac", ""), "ip": h.get("ip", ""), "hostname": h.get("name", "")}
            for h in root.findall("./ip/dhcp/host") if h.get("mac")
        ],
        "dns_forwarders": [x.get("addr") for x in root.findall("./dns/forwarder") if x.get("addr")],
        "autostart": bool(autostart),
    }


class InfrastructureService:
    def __init__(self, driver, db):
        self.driver, self.db = driver, db
        if driver.driver_mode != "libvirt":
            raise DriverError("The infrastructure workspace requires the native libvirt driver.")
        self.conn = driver._get_conn()

    def domain(self, name, stopped=False):
        dom = self.driver._lookup_dom(name)
        if stopped and dom.isActive():
            raise InvalidStateTransitionError(f"Shut down '{name}' before changing persistent hardware.")
        return dom

    def attachments(self, network):
        rows = []
        for dom in self.conn.listAllDomains():
            roots = [(False, ET.fromstring(dom.XMLDesc(2)))]
            if dom.isActive():
                roots.append((True, ET.fromstring(dom.XMLDesc(0))))
            for live, root in roots:
                for nic in root.findall("./devices/interface"):
                    source = nic.find("source")
                    if source is not None and source.get("network") == network:
                        mac = nic.find("mac")
                        item = {"vm": dom.name(), "mac": mac.get("address") if mac is not None else "", "live": live}
                        if item not in rows:
                            rows.append(item)
        return rows

    def networks(self):
        rows = []
        for net in self.conn.listAllNetworks():
            root = ET.fromstring(net.XMLDesc(0))
            spec = network_spec(root, net.autostart())
            leases = []
            if net.isActive():
                leases = [
                    {"mac": x.get("mac", ""), "ip": x.get("ipaddr", ""), "hostname": x.get("hostname") or ""}
                    for x in net.DHCPLeases()
                ]
            rows.append({**spec, "uuid": net.UUIDString(), "active": bool(net.isActive()),
                         "leases": leases, "attachments": self.attachments(net.name())})
        return rows

    def check_network(self, spec, existing=None):
        interfaces = host_interfaces()
        devices = {x["ifname"]: x for x in interfaces}
        if spec.mode == "bridge":
            if spec.bridge not in devices or not devices[spec.bridge]["is_bridge"]:
                raise DriverError("Select an existing Linux bridge, or create one in Host bridges.")
            # Sharing a libvirt-managed bridge through an external network bypasses its policy.
            for net in self.conn.listAllNetworks():
                other = network_spec(ET.fromstring(net.XMLDesc(0)))
                if net.name() != existing and other["bridge"] == spec.bridge and other["mode"] not in ("bridge", "direct"):
                    raise DriverError("This bridge is managed by another libvirt network.")
        if spec.uplink:
            if spec.uplink not in devices or spec.uplink.startswith(("tailscale", "vnet", "virbr", "lo")):
                raise DriverError("Select an existing physical or VLAN uplink.")
        if spec.mode in ("bridge", "direct"):
            return
        subnet = ipaddress.ip_interface(spec.cidr).network
        for net in self.conn.listAllNetworks():
            if net.name() == existing:
                continue
            root = ET.fromstring(net.XMLDesc(0))
            for ip in root.findall("ip"):
                if ip.get("family", "ipv4") != "ipv4":
                    continue
                other = ipaddress.ip_network(ip.get("address") + "/" + (ip.get("prefix") or ip.get("netmask", "24")), strict=False)
                if subnet.overlaps(other):
                    raise DriverError(f"The subnet overlaps network '{net.name()}'.")
        own_bridge = ""
        if existing:
            own_bridge = network_spec(ET.fromstring(self.conn.networkLookupByName(existing).XMLDesc(0)))["bridge"]
        for device in interfaces:
            if device["ifname"] == own_bridge:
                continue
            for addr in device.get("addr_info", []):
                if addr["family"] == "inet":
                    other = ipaddress.ip_network(f'{addr["local"]}/{addr["prefixlen"]}', strict=False)
                    if subnet.overlaps(other):
                        raise DriverError(f"The subnet overlaps host interface '{device['ifname']}'.")

    def save_network(self, spec, existing=None):
        self.check_network(spec, existing)
        old_xml, old_autostart, active = None, False, False
        if existing:
            net = self.conn.networkLookupByName(existing)
            if spec.name != existing:
                raise DriverError("Network names cannot be changed.")
            if any(x["live"] for x in self.attachments(existing)):
                raise InvalidStateTransitionError("Running VMs use this network. Edit reservations separately, or stop those VMs first.")
            old_xml, old_autostart, active = net.XMLDesc(0), bool(net.autostart()), bool(net.isActive())
            if active:
                net.destroy()
        elif any(n.name() == spec.name for n in self.conn.listAllNetworks()):
            raise DriverError("A network with this name already exists.")
        try:
            network_uuid = ET.fromstring(old_xml).findtext("uuid") if old_xml else None
            net = self.conn.networkDefineXML(network_xml(spec, network_uuid))
            net.setAutostart(int(spec.autostart))
            if active or existing is None:
                net.create()
        except Exception:
            if old_xml:
                net = self.conn.networkDefineXML(old_xml)
                net.setAutostart(int(old_autostart))
                if active and not net.isActive():
                    net.create()
            else:
                try:
                    net = self.conn.networkLookupByName(spec.name)
                    if net.isActive():
                        net.destroy()
                    net.undefine()
                except Exception:
                    pass
            raise
        return next(x for x in self.networks() if x["name"] == spec.name)

    def set_reservations(self, name, reservations):
        import libvirt
        net = self.conn.networkLookupByName(name)
        spec = network_spec(ET.fromstring(net.XMLDesc(0)), net.autostart())
        validated = NetworkSpec(**{**spec, "reservations": [x.model_dump() for x in reservations]})
        if validated.mode not in ("nat", "isolated", "route") or not validated.dhcp:
            raise DriverError("Reservations require a network with managed DHCP.")
        old = {x["mac"]: x for x in spec["reservations"]}
        new = {x.mac: x.model_dump() for x in reservations}
        flags = libvirt.VIR_NETWORK_UPDATE_AFFECT_CONFIG
        if net.isActive():
            flags |= libvirt.VIR_NETWORK_UPDATE_AFFECT_LIVE
        changes = []
        def host_xml(item):
            attrs = {"mac": item["mac"], "ip": item["ip"]}
            if item.get("hostname"):
                attrs["name"] = item["hostname"]
            return ET.tostring(ET.Element("host", **attrs), encoding="unicode")
        try:
            for mac, item in old.items():
                if new.get(mac) != item:
                    net.update(libvirt.VIR_NETWORK_UPDATE_COMMAND_DELETE, libvirt.VIR_NETWORK_SECTION_IP_DHCP_HOST, 0, host_xml(item), flags)
                    changes.append((libvirt.VIR_NETWORK_UPDATE_COMMAND_ADD_LAST, item))
            for mac, item in new.items():
                if old.get(mac) != item:
                    net.update(libvirt.VIR_NETWORK_UPDATE_COMMAND_ADD_LAST, libvirt.VIR_NETWORK_SECTION_IP_DHCP_HOST, 0, host_xml(item), flags)
                    changes.append((libvirt.VIR_NETWORK_UPDATE_COMMAND_DELETE, item))
        except Exception:
            for command, item in reversed(changes):
                net.update(command, libvirt.VIR_NETWORK_SECTION_IP_DHCP_HOST, 0, host_xml(item), flags)
            raise
        return next(x for x in self.networks() if x["name"] == name)

    def network_action(self, name, action):
        net = self.conn.networkLookupByName(name)
        attachments = self.attachments(name)
        if action in ("stop", "delete") and Path(HELPER).is_file():
            if any(rule["network"] == name for rule in helper("inventory")["forwards"]):
                raise DriverError("Remove this network's port forwards before stopping or deleting it.")
        if action in ("stop", "delete") and any(x["live"] for x in attachments):
            raise InvalidStateTransitionError("Running VM interfaces are using this network.")
        if action == "delete" and attachments:
            raise InvalidStateTransitionError("Detach this network from all VM configurations before deleting it.")
        if action == "start" and not net.isActive():
            net.create()
        if action == "stop" and net.isActive():
            net.destroy()
        if action == "delete":
            if net.isActive():
                net.destroy()
            net.undefine()
        return {"action": action, "network": name}

    def hardware(self, name):
        dom = self.domain(name)
        root = ET.fromstring(dom.XMLDesc(2))
        live = ET.fromstring(dom.XMLDesc(0))
        profiles = get_record(self.db, "address:" + dom.UUIDString(), {"interfaces": {}})
        detected = {}
        if dom.isActive():
            try:
                for item in dom.interfaceAddresses(1).values():
                    detected[item["hwaddr"].lower()] = [a["addr"] for a in item["addrs"]]
            except Exception:
                pass
        for net in self.conn.listAllNetworks():
            if net.isActive():
                for lease in net.DHCPLeases():
                    detected.setdefault(lease.get("mac", "").lower(), []).append(lease["ipaddr"])
        nics = []
        for nic in root.findall("./devices/interface"):
            mac = nic.find("mac").get("address")
            source, model = nic.find("source"), nic.find("model")
            nics.append({"mac": mac, "network": source.attrib if source is not None else {},
                         "model": model.get("type") if model is not None else "virtio",
                         "profile": profiles["interfaces"].get(mac),
                         "detected": sorted(set(detected.get(mac, [])))})
        disks = []
        primary = next((d.find("target").get("dev") for d in root.findall("./devices/disk")
                        if d.get("device") == "disk" and d.find("readonly") is None), "")
        for disk in root.findall("./devices/disk"):
            source, target = disk.find("source"), disk.find("target")
            if target is None:
                continue
            path = source.get("file", "") if source is not None else ""
            driver = disk.find("driver")
            row = {"device": target.get("dev"), "bus": target.get("bus"), "path": path,
                   "format": driver.get("type", "raw") if driver is not None else "raw",
                   "readonly": disk.find("readonly") is not None,
                   "system": target.get("dev") == primary, "type": disk.get("device"),
                   "seed": path.lower().endswith(".iso") and disk.get("device") == "disk",
                   "capacity_gb": None, "allocation_gb": None, "pool": ""}
            try:
                vol = self.conn.storageVolLookupByPath(path)
                row.update(capacity_gb=vol.info()[1] / GiB, allocation_gb=vol.info()[2] / GiB,
                           pool=vol.storagePoolLookupByVolume().name())
            except Exception:
                pass
            disks.append(row)
        return {"name": name, "uuid": dom.UUIDString(), "running": bool(dom.isActive()),
                "interfaces": nics, "disks": disks, "address_status": profiles.get("status", "unconfigured"),
                "pending_hardware": ET.tostring(root) != ET.tostring(live) if dom.isActive() else False}

    def assert_unused_volume(self, path, excluding=None):
        assert_volume_unused(self.conn, path, excluding)

    def attach_disk(self, name, spec):
        dom = self.domain(name, stopped=True)
        old = dom.XMLDesc(2)
        root = ET.fromstring(old)
        pool = self.conn.storagePoolLookupByName(spec.pool)
        assert_pool_mounted(pool)
        created = False
        if spec.volume:
            vol = pool.storageVolLookupByName(spec.volume)
            self.assert_unused_volume(vol.path())
            volume_root = ET.fromstring(vol.XMLDesc(0))
            fmt = volume_root.find("./target/format").get("type")
            if fmt not in ("qcow2", "raw") or vol.path().lower().endswith(".iso"):
                raise DriverError("Select a writable RAW or QCOW2 guest disk.")
        else:
            if pool.info()[3] < 16 * 1024 ** 2:
                raise DriverError("The pool has too little free space for disk metadata.")
            device = next_free_disk_device([x.find("target").get("dev") for x in root.findall("./devices/disk")], spec.bus)
            result = self.driver.create_volume(spec.pool, f"{name}-{device}-{uuid.uuid4().hex[:8]}.qcow2", spec.capacity_gb, "qcow2")
            vol = self.conn.storageVolLookupByPath(result["path"])
            fmt, created = "qcow2", True
        device = next_free_disk_device([x.find("target").get("dev") for x in root.findall("./devices/disk")], spec.bus)
        try:
            self.conn.defineXML(add_disk_to_domain_xml(old, disk_path=vol.path(), device=device, fmt=fmt, bus=spec.bus))
        except Exception:
            if created:
                vol.delete(0)
            raise
        return self.hardware(name)

    def grow_disk(self, name, device, capacity_gb):
        dom = self.domain(name, stopped=True)
        root = ET.fromstring(dom.XMLDesc(2))
        disk = next((x for x in root.findall("./devices/disk") if x.find("target").get("dev") == device), None)
        if disk is None:
            raise ResourceNotFoundError("Disk not found.")
        if disk.get("device") != "disk" or disk.find("readonly") is not None:
            raise DriverError("This is a protected provisioning or installation device.")
        vol = self.conn.storageVolLookupByPath(disk.find("source").get("file"))
        assert_pool_mounted(vol.storagePoolLookupByVolume())
        self.assert_unused_volume(vol.path(), excluding=name)
        target, current = capacity_gb * GiB, vol.info()[1]
        if target <= current:
            raise DriverError("Choose a larger capacity. Shrinking is not supported.")
        vol.resize(target, 0)
        return {"hardware": self.hardware(name), "guest_action": "Expand the guest partition and filesystem to use the added capacity."}

    def detach_disk(self, name, device):
        dom = self.domain(name, stopped=True)
        root = ET.fromstring(dom.XMLDesc(2))
        disks = root.findall("./devices/disk")
        disk = next((d for d in disks if d.find("target").get("dev") == device), None)
        primary = next((d for d in disks if d.get("device") == "disk" and d.find("readonly") is None), None)
        if disk is None:
            raise ResourceNotFoundError("Disk not found.")
        if disk is primary or disk.find("readonly") is not None or disk.get("device") != "disk":
            raise DriverError("The system disk and provisioning devices are protected.")
        root.find("devices").remove(disk)
        self.conn.defineXML(ET.tostring(root, encoding="unicode"))
        return self.hardware(name)

    def nic(self, name, spec, existing=None):
        dom = self.domain(name, stopped=True)
        old_xml = dom.XMLDesc(2)
        root = ET.fromstring(old_xml)
        net = self.conn.networkLookupByName(spec.network)
        spec.mac = existing or spec.mac or "52:54:00:" + ":".join(f"{b:02x}" for b in secrets.token_bytes(3))
        for other in self.conn.listAllDomains():
            for nic in ET.fromstring(other.XMLDesc(2)).findall("./devices/interface"):
                if nic.find("mac").get("address").lower() == spec.mac and (other.name() != name or not existing):
                    raise DriverError("This MAC address is already assigned.")
        devices = root.find("devices")
        previous = next((n for n in devices.findall("interface") if n.find("mac").get("address") == existing), None)
        if existing and previous is None:
            raise ResourceNotFoundError("Network card not found.")
        if previous is not None:
            devices.remove(previous)
        nic = ET.SubElement(devices, "interface", type="network")
        ET.SubElement(nic, "mac", address=spec.mac)
        ET.SubElement(nic, "source", network=spec.network)
        ET.SubElement(nic, "model", type=spec.model)
        profiles = get_record(self.db, "address:" + dom.UUIDString(), {"interfaces": {}})
        old_reservations = None
        previous_reservations = None
        previous_network = None
        previous_profile = profiles["interfaces"].get(spec.mac, {})
        if previous is not None:
            previous_network = previous.find("source").get("network")
        if previous_profile.get("mode") == "reservation" and previous_network and (
            spec.address.mode != "reservation" or previous_network != spec.network
        ):
            previous_net = self.conn.networkLookupByName(previous_network)
            previous_reservations = network_spec(ET.fromstring(previous_net.XMLDesc(0)))["reservations"]
        if spec.address.mode == "reservation":
            current = network_spec(ET.fromstring(net.XMLDesc(0)), net.autostart())
            reserved_address = ipaddress.ip_interface(spec.address.addresses[0])
            if reserved_address.network != ipaddress.ip_interface(current["cidr"]).network:
                raise DriverError("The reservation prefix must match the network subnet.")
            address = str(reserved_address.ip)
            old_reservations = current["reservations"]
            reservations = [Reservation(**x) for x in old_reservations if x["mac"] != spec.mac]
            reservations.append(Reservation(mac=spec.mac, ip=address, hostname=name))
            self.set_reservations(spec.network, reservations)
        try:
            if previous_reservations is not None:
                self.set_reservations(previous_network, [Reservation(**x) for x in previous_reservations if x["mac"] != spec.mac])
            self.conn.defineXML(ET.tostring(root, encoding="unicode"))
            profiles["interfaces"][spec.mac] = spec.address.model_dump()
            profiles["status"] = "guest-apply-required"
            put_record(self.db, "address:" + dom.UUIDString(), "address", profiles)
        except Exception:
            self.conn.defineXML(old_xml)
            if old_reservations is not None:
                self.set_reservations(spec.network, [Reservation(**x) for x in old_reservations])
            if previous_reservations is not None:
                self.set_reservations(previous_network, [Reservation(**x) for x in previous_reservations])
            raise
        return self.hardware(name)

    def detach_nic(self, name, mac):
        dom = self.domain(name, stopped=True)
        old_xml = dom.XMLDesc(2)
        root = ET.fromstring(old_xml)
        devices = root.find("devices")
        nic = next((n for n in devices.findall("interface") if n.find("mac").get("address") == mac), None)
        if nic is None:
            raise ResourceNotFoundError("Network card not found.")
        profiles = get_record(self.db, "address:" + dom.UUIDString(), {"interfaces": {}})
        profile = profiles["interfaces"].get(mac, {})
        network_name = nic.find("source").get("network")
        reservations = None
        if profile.get("mode") == "reservation" and network_name:
            net = self.conn.networkLookupByName(network_name)
            reservations = network_spec(ET.fromstring(net.XMLDesc(0)))["reservations"]
        devices.remove(nic)
        try:
            if reservations is not None:
                self.set_reservations(network_name, [Reservation(**x) for x in reservations if x["mac"] != mac])
            self.conn.defineXML(ET.tostring(root, encoding="unicode"))
            profiles["interfaces"].pop(mac, None)
            profiles["status"] = "guest-apply-required"
            put_record(self.db, "address:" + dom.UUIDString(), "address", profiles)
        except Exception:
            self.conn.defineXML(old_xml)
            if reservations is not None:
                self.set_reservations(network_name, [Reservation(**x) for x in reservations])
            raise
        return self.hardware(name)

    def seed_network(self, name):
        import yaml
        dom = self.domain(name, stopped=True)
        root = ET.fromstring(dom.XMLDesc(2))
        profiles = get_record(self.db, "address:" + dom.UUIDString(), {"interfaces": {}})
        config = {"version": 2, "ethernets": {}}
        for nic in root.findall("./devices/interface"):
            mac = nic.find("mac").get("address")
            item = profiles["interfaces"].get(mac, {"mode": "dhcp", "default_route": True, "metric": 100})
            eth = {"match": {"macaddress": mac}, "dhcp4": item["mode"] != "static",
                   "dhcp4-overrides": {"use-routes": item["default_route"], "route-metric": item["metric"]}}
            if item["mode"] == "static":
                eth["addresses"] = item["addresses"]
                if item.get("gateway"):
                    destination = "::/0" if ":" in item["gateway"] else "0.0.0.0/0"
                    eth["routes"] = [{"to": destination, "via": item["gateway"], "metric": item["metric"]}]
            if item.get("dns"):
                eth["nameservers"] = {"addresses": item["dns"]}
            config["ethernets"]["nic" + mac.replace(":", "")] = eth
        disk = next((d for d in root.findall("./devices/disk") if d.find("source") is not None
                     and (d.find("source").get("file", "").endswith("-cidata.iso")
                          or "-network-" in Path(d.find("source").get("file", "")).name)), None)
        if disk is None:
            raise DriverError("This VM has no cloud provisioning seed. Use guest-agent apply or manual guest configuration.")
        source = disk.find("source")
        if disk.get("device") == "cdrom":
            used = [d.find("target").get("dev") for d in root.findall("./devices/disk") if d is not disk]
            disk.set("device", "disk")
            target = disk.find("target")
            target.set("dev", next_free_disk_device(used, "virtio"))
            target.set("bus", "virtio")
            for address in disk.findall("address"):
                disk.remove(address)
        vol = self.conn.storageVolLookupByPath(source.get("file"))
        pool = vol.storagePoolLookupByVolume()
        stream = self.conn.newStream(0)
        vol.download(stream, 0, 0, 0)
        fd = os.memfd_create("cloud-seed")
        try:
            stream.recvAll(lambda s, data, opaque: os.write(fd, data), None)
            stream.finish()
            def extract(path):
                return subprocess.check_output(["isoinfo", "-R", "-i", f"/proc/self/fd/{fd}", "-x", path], pass_fds=(fd,), timeout=15)
            user_data, meta_data = extract("/user-data"), extract("/meta-data")
        finally:
            os.close(fd)
        if not user_data or not meta_data:
            raise DriverError("The original seed is missing user-data or meta-data.")
        user_data = normalize_user_data(user_data).encode()
        with tempfile.TemporaryDirectory() as work:
            for filename, data in [("user-data", user_data), ("meta-data", meta_data),
                                   ("network-config", yaml.safe_dump(config).encode())]:
                path = Path(work, filename)
                path.write_bytes(data)
                path.chmod(0o600)
            output = str(Path(work, "seed.iso"))
            subprocess.run(["genisoimage", "-quiet", "-output", output, "-volid", "cidata", "-joliet", "-rock",
                            str(Path(work, "user-data")), str(Path(work, "meta-data")), str(Path(work, "network-config"))], check=True, capture_output=True, timeout=30)
            seed_name = name + "-network-" + uuid.uuid4().hex[:10] + ".iso"
            new = self.driver.create_volume(pool.name(), seed_name, 0, "raw", capacity_bytes=Path(output).stat().st_size)
            new_vol = self.conn.storageVolLookupByPath(new["path"])
            try:
                stream = self.conn.newStream(0)
                new_vol.upload(stream, 0, 0, 0)
                with open(output, "rb") as f:
                    stream.sendAll(lambda s, size, opaque: f.read(size), None)
                stream.finish()
                source.set("file", new["path"])
                self.conn.defineXML(ET.tostring(root, encoding="unicode"))
            except Exception:
                new_vol.delete(0)
                raise
        if Path(vol.path()).name.startswith(name + "-network-"):
            try:
                self.assert_unused_volume(vol.path())
                vol.delete(0)
            except DriverError:
                pass
        profiles["status"] = "prepared-first-boot"
        put_record(self.db, "address:" + dom.UUIDString(), "address", profiles)
        return {"status": "prepared-first-boot", "message": "Cloud-Init reads this at first initialization. For an already initialized guest, use guest-agent apply."}

    def apply_guest_network(self, name):
        import libvirt
        dom = self.domain(name)
        if not dom.isActive():
            raise InvalidStateTransitionError("Start the VM before applying guest network settings.")
        hardware = self.hardware(name)
        if any(n["profile"] is None for n in hardware["interfaces"]):
            raise DriverError("Save an address profile for every network card before applying guest configuration.")
        settings = {n["mac"]: n["profile"] for n in hardware["interfaces"]}
        script = Path(__file__).with_name("guest_network.py").read_text()
        payload = base64.b64encode(json.dumps(settings).encode()).decode()
        command = {"execute": "guest-exec", "arguments": {
            "path": "/usr/bin/python3", "arg": ["-c", script, payload], "capture-output": True}}
        response = json.loads(dom.qemuAgentCommand(json.dumps(command), 10, 0))
        pid = response["return"]["pid"]
        put_record(self.db, "guest-task:" + dom.UUIDString(), "guest-task", {"pid": pid, "started": time.time()})
        profiles = get_record(self.db, "address:" + dom.UUIDString(), {"interfaces": {}})
        profiles["status"] = "applying"
        put_record(self.db, "address:" + dom.UUIDString(), "address", profiles)
        return {"status": "running", "pid": pid}

    def guest_task(self, name):
        dom = self.domain(name)
        task = get_record(self.db, "guest-task:" + dom.UUIDString())
        if not task:
            return {"status": "none"}
        if task.get("result"):
            return task["result"]
        response = json.loads(dom.qemuAgentCommand(json.dumps(
            {"execute": "guest-exec-status", "arguments": {"pid": task["pid"]}}), 10, 0))["return"]
        if not response.get("exited"):
            return {"status": "running"}
        status = "applied" if response.get("exitcode") == 0 else "failed"
        details = base64.b64decode(response.get("out-data", "")).decode(errors="replace")[-2000:]
        error = base64.b64decode(response.get("err-data", "")).decode(errors="replace")[-2000:]
        profiles = get_record(self.db, "address:" + dom.UUIDString(), {"interfaces": {}})
        profiles["status"] = status
        put_record(self.db, "address:" + dom.UUIDString(), "address", profiles)
        result = {"status": status, "details": details, "error": error}
        task["result"] = result
        put_record(self.db, "guest-task:" + dom.UUIDString(), "guest-task", task)
        return result
