"""Protect attached volumes and base images used by backing chains."""
from xml.etree import ElementTree as ET
from ..drivers.base import DriverError


def assert_volume_unused(conn, path, excluding=None):
    for dom in conn.listAllDomains():
        flags = [2, 0] if dom.isActive() else [2]
        for flag in flags:
            root = ET.fromstring(dom.XMLDesc(flag))
            if dom.name() != excluding:
                if any(source.get("file") == path for source in root.findall("./devices/disk/source")):
                    raise DriverError(f"The volume is attached to '{dom.name()}'.")
            if any(source.get("file") == path for source in root.findall(".//backingStore/source")):
                raise DriverError(f"The image is a backing file for '{dom.name()}'.")
    for pool in conn.listAllStoragePools():
        if not pool.isActive():
            continue
        for vol in pool.listAllVolumes():
            root = ET.fromstring(vol.XMLDesc(0))
            if root.findtext("./backingStore/path") == path:
                raise DriverError(f"The image is a backing file for volume '{vol.name()}'.")


def assert_pool_mounted(pool):
    import os
    target = ET.fromstring(pool.XMLDesc(0)).findtext("./target/path", "")
    if not pool.isActive():
        raise DriverError("The storage pool is inactive.")
    with open("/etc/fstab", encoding="utf-8") as f:
        configured = any(len(parts := line.split()) >= 2 and not parts[0].startswith("#") and parts[1] == target for line in f)
    if configured and not os.path.ismount(target):
        raise DriverError(f"The expected filesystem at '{target}' is not mounted.")
