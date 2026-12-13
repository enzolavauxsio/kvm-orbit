"""Executed inside a guest through QEMU Guest Agent after explicit user action."""
import base64
import ipaddress
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time


def run(args):
    subprocess.run(args, check=True, capture_output=True, text=True, timeout=60)


def render_networkd(mac, profile):
    lines = ["[Match]", "MACAddress=" + mac, "", "[Network]"]
    lines.append("DHCP=ipv4" if profile["mode"] != "static" else "DHCP=no")
    for address in profile.get("addresses", []) if profile["mode"] == "static" else []:
        lines.append("Address=" + address)
    lines += ["DNS=" + x for x in profile.get("dns", [])]
    lines += ["", "[DHCPv4]", "UseRoutes=" + str(profile["default_route"]).lower(),
              "RouteMetric=" + str(profile["metric"])]
    if profile.get("gateway"):
        lines += ["", "[Route]", "Gateway=" + profile["gateway"], "Metric=" + str(profile["metric"])]
    return "\n".join(lines) + "\n"


def apply(profiles):
    if not profiles:
        raise RuntimeError("No guest interfaces were configured.")
    actual = {p.joinpath("address").read_text().strip(): p.name
              for p in Path("/sys/class/net").iterdir() if p.joinpath("address").exists()}
    if any(mac not in actual for mac in profiles):
        raise RuntimeError("The guest cannot find every configured MAC address.")
    backup = Path("/var/lib/kvm-orbit/network-backups") / str(time.time_ns())
    backup.mkdir(parents=True, mode=0o700)
    originals = {}
    def write(path, content):
        path = Path(path)
        originals[path] = path.read_bytes() if path.exists() else None
        if path.exists():
            shutil.copy2(path, backup / (str(path).replace("/", "_")))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        path.chmod(0o600)
    def restore():
        for path, content in originals.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(content)
    commands = []
    try:
        if shutil.which("netplan"):
            ethernets = {}
            for mac, profile in profiles.items():
                item = {"match": {"macaddress": mac}, "dhcp4": profile["mode"] != "static",
                        "dhcp4-overrides": {"use-routes": profile["default_route"], "route-metric": profile["metric"]}}
                if profile["mode"] == "static":
                    item["addresses"] = profile["addresses"]
                if profile.get("dns"):
                    item["nameservers"] = {"addresses": profile["dns"]}
                if profile.get("gateway"):
                    item["routes"] = [{"to": "default", "via": profile["gateway"], "metric": profile["metric"]}]
                ethernets[actual[mac]] = item
            for path in list(Path("/etc/netplan").glob("*.yaml")) + list(Path("/etc/netplan").glob("*.yml")):
                originals[path] = path.read_bytes()
                shutil.copy2(path, backup / path.name)
                path.unlink()
            write("/etc/netplan/90-kvm-orbit.yaml", json.dumps({"network": {"version": 2, "ethernets": ethernets}}, indent=2))
            run(["netplan", "generate"])
            commands = [["netplan", "apply"]]
        elif Path("/etc/alpine-release").exists():
            lines = ["auto lo", "iface lo inet loopback", ""]
            for mac, profile in profiles.items():
                name = actual[mac]
                method = "static" if profile["mode"] == "static" else "dhcp"
                lines += ["auto " + name, f"iface {name} inet {method}"]
                if method == "static":
                    for address in profile["addresses"]:
                        parsed = ipaddress.ip_interface(address)
                        if parsed.version != 4:
                            raise RuntimeError("Alpine guest apply currently requires IPv4 static addresses.")
                        lines.append("    address " + str(parsed))
                    if profile.get("gateway"):
                        lines.append("    gateway " + profile["gateway"])
                elif not profile["default_route"]:
                    raise RuntimeError("For Alpine DHCP without a default route, configure the guest manually.")
                if profile.get("dns"):
                    lines.append("    dns-nameservers " + " ".join(profile["dns"]))
                lines += ["    metric " + str(profile["metric"]), ""]
            write("/etc/network/interfaces", "\n".join(lines))
            commands = [["rc-service", "networking", "restart"]]
        elif shutil.which("networkctl"):
            for mac, profile in profiles.items():
                write("/etc/systemd/network/00-kvm-orbit-" + mac.replace(":", "") + ".network",
                      render_networkd(mac, profile))
            commands = [["networkctl", "reload"]] + [["networkctl", "reconfigure", actual[m]] for m in profiles]
        else:
            raise RuntimeError("Guest networking is unsupported. Apply the saved profile manually.")
        write("/etc/cloud/cloud.cfg.d/99-kvm-orbit-network.cfg", "network:\n  config: disabled\n")
        for command in commands:
            run(command)
    except Exception:
        restore()
        for command in commands:
            try:
                run(command)
            except Exception:
                pass
        raise
    print(json.dumps({"applied": list(profiles), "backup": str(backup)}))


if __name__ == "__main__":
    try:
        apply(json.loads(base64.b64decode(sys.argv[1])))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
