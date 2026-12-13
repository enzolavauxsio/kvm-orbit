"""Shared QEMU Guest Agent (QGA) protocol parsers, telemetry reader, and guest-exec runner."""

import base64
import time
from typing import Any, Callable


def parse_proc_meminfo(text: str) -> tuple[float | None, float | None, float | None]:
    """Parse /proc/meminfo text and return (total_mb, available_mb, used_percent)."""
    values_kb: dict[str, int] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        parts = rest.strip().split()
        if parts and parts[0].isdigit():
            values_kb[key.strip()] = int(parts[0])

    total_kb = values_kb.get("MemTotal")
    if not total_kb or total_kb <= 0:
        return None, None, None

    avail_kb = values_kb.get("MemAvailable")
    if avail_kb is None:
        avail_kb = (
            values_kb.get("MemFree", 0)
            + values_kb.get("Buffers", 0)
            + values_kb.get("Cached", 0)
        )
    total_mb = round(total_kb / 1024, 1)
    avail_mb = round(max(0, avail_kb) / 1024, 1)
    used_pct = round(max(0.0, min(100.0, ((total_kb - avail_kb) / total_kb) * 100.0)), 1)
    return total_mb, avail_mb, used_pct


def parse_proc_uptime(text: str) -> int | None:
    """Parse /proc/uptime text and return integer seconds."""
    parts = text.strip().split()
    if not parts:
        return None
    try:
        return int(float(parts[0]))
    except ValueError:
        return None


def build_unavailable_guest_info(vm_name: str, vm_state: str, reason: str) -> dict[str, Any]:
    """Build a standard unavailable response for QGA info queries."""
    return {
        "vm_name": vm_name,
        "vm_state": vm_state,
        "available": False,
        "reason": reason,
        "hostname": "",
        "os_name": "",
        "os_pretty_name": "",
        "kernel_release": "",
        "kernel_version": "",
        "uptime_seconds": None,
        "memory_total_mb": None,
        "memory_available_mb": None,
        "memory_used_percent": None,
        "filesystems": [],
        "interfaces": [],
        "users": [],
    }


def _read_guest_file(qga_call: Callable[[dict], dict], path: str, max_bytes: int = 8192) -> str:
    """Read a text file inside the guest OS via QGA guest-file-open/read/close."""
    opened = qga_call({"execute": "guest-file-open", "arguments": {"path": path, "mode": "r"}})
    handle = opened.get("return")
    if handle is None:
        return ""
    try:
        read_res = qga_call({"execute": "guest-file-read", "arguments": {"handle": handle, "count": max_bytes}})
        buf_b64 = (read_res.get("return") or {}).get("buf-b64", "")
        if not buf_b64:
            return ""
        return base64.b64decode(buf_b64).decode("utf-8", errors="replace")
    finally:
        try:
            qga_call({"execute": "guest-file-close", "arguments": {"handle": handle}})
        except Exception:
            pass


def collect_guest_agent_info(
    vm_name: str,
    vm_state: str,
    qga_call: Callable[[dict], dict],
) -> dict[str, Any]:
    """Query QEMU Guest Agent for OS, memory, uptime, filesystems, interfaces, and users."""
    try:
        qga_call({"execute": "guest-ping"})
    except Exception as exc:
        return build_unavailable_guest_info(
            vm_name,
            vm_state,
            f"Le QEMU Guest Agent ne répond pas dans l'invité ({exc}).",
        )

    info = build_unavailable_guest_info(vm_name, vm_state, "")
    info["available"] = True

    try:
        host_res = qga_call({"execute": "guest-get-host-name"}).get("return") or {}
        info["hostname"] = str(host_res.get("host-name", ""))
    except Exception:
        pass

    try:
        os_res = qga_call({"execute": "guest-get-osinfo"}).get("return") or {}
        info["os_name"] = str(os_res.get("name", ""))
        info["os_pretty_name"] = str(os_res.get("pretty-name", ""))
        info["kernel_release"] = str(os_res.get("kernel-release", ""))
        info["kernel_version"] = str(os_res.get("kernel-version", ""))
    except Exception:
        pass

    try:
        fs_list = qga_call({"execute": "guest-get-fsinfo"}).get("return") or []
        parsed_fs = []
        for fs in fs_list:
            mountpoint = fs.get("mountpoint", "")
            if not mountpoint:
                continue
            total_bytes = int(fs.get("total-bytes", 0) or 0)
            used_bytes = int(fs.get("used-bytes", 0) or 0)
            total_gb = round(total_bytes / (1024 ** 3), 2) if total_bytes > 0 else 0.0
            used_gb = round(used_bytes / (1024 ** 3), 2) if used_bytes > 0 else 0.0
            usage_pct = round((used_bytes / total_bytes) * 100.0, 1) if total_bytes > 0 else 0.0
            parsed_fs.append(
                {
                    "name": str(fs.get("name", "")),
                    "mountpoint": str(mountpoint),
                    "fs_type": str(fs.get("type", "")),
                    "total_gb": total_gb,
                    "used_gb": used_gb,
                    "usage_percent": usage_pct,
                }
            )
        info["filesystems"] = parsed_fs
    except Exception:
        pass

    try:
        net_list = qga_call({"execute": "guest-network-get-interfaces"}).get("return") or []
        parsed_nets = []
        for iface in net_list:
            ips = []
            for ip in iface.get("ip-addresses") or []:
                addr = ip.get("ip-address", "")
                if not addr:
                    continue
                prefix = ip.get("prefix")
                ips.append(f"{addr}/{prefix}" if prefix is not None else addr)
            parsed_nets.append(
                {
                    "name": str(iface.get("name", "")),
                    "mac": str(iface.get("hardware-address", "")),
                    "ip_addresses": ips,
                }
            )
        info["interfaces"] = parsed_nets
    except Exception:
        pass

    try:
        users_list = qga_call({"execute": "guest-get-users"}).get("return") or []
        seen: list[str] = []
        for u in users_list:
            uname = str(u.get("user", "")).strip()
            if uname and uname not in seen:
                seen.append(uname)
        info["users"] = seen
    except Exception:
        pass

    try:
        mem_txt = _read_guest_file(qga_call, "/proc/meminfo")
        total_mb, avail_mb, used_pct = parse_proc_meminfo(mem_txt)
        info["memory_total_mb"] = total_mb
        info["memory_available_mb"] = avail_mb
        info["memory_used_percent"] = used_pct
    except Exception:
        pass

    try:
        uptime_txt = _read_guest_file(qga_call, "/proc/uptime", max_bytes=256)
        info["uptime_seconds"] = parse_proc_uptime(uptime_txt)
    except Exception:
        pass

    return info


def run_guest_exec(
    vm_name: str,
    qga_call: Callable[[dict], dict],
    *,
    path: str,
    args: list[str] | None = None,
    timeout_seconds: int = 15,
) -> dict[str, Any]:
    """Execute a command inside the guest via QGA guest-exec and poll until exit or timeout."""
    started = time.monotonic()
    exec_res = qga_call(
        {
            "execute": "guest-exec",
            "arguments": {
                "path": path,
                "arg": list(args or []),
                "capture-output": True,
            },
        }
    )
    pid = int((exec_res.get("return") or {})["pid"])

    deadline = started + max(1, timeout_seconds)
    status_ret: dict[str, Any] = {}
    while True:
        status_res = qga_call({"execute": "guest-exec-status", "arguments": {"pid": pid}})
        status_ret = status_res.get("return") or {}
        if status_ret.get("exited"):
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(0.25)

    out_b64 = status_ret.get("out-data", "")
    err_b64 = status_ret.get("err-data", "")
    stdout = base64.b64decode(out_b64).decode("utf-8", errors="replace")[:32_768] if out_b64 else ""
    stderr = base64.b64decode(err_b64).decode("utf-8", errors="replace")[:32_768] if err_b64 else ""
    duration_ms = int((time.monotonic() - started) * 1000)

    return {
        "vm_name": vm_name,
        "pid": pid,
        "exited": bool(status_ret.get("exited", False)),
        "exit_code": status_ret.get("exitcode"),
        "stdout": stdout,
        "stderr": stderr,
        "duration_ms": duration_ms,
    }
