"""Tests for QEMU Guest Agent (QGA) telemetry, remote exec, and fsfreeze snapshots."""

import base64
import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.drivers.libvirt_native import LibvirtNativeDriver


def _auth_header(client, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_guest_agent_info_running_and_shutoff(client):
    viewer_h = _auth_header(client, "viewer", "viewer123")

    running = client.get("/api/v1/vms/ubuntu-app-01/guest-agent", headers=viewer_h)
    assert running.status_code == 200, running.text
    data = running.json()
    assert data["available"] is True
    assert data["os_pretty_name"]
    assert data["memory_total_mb"] > 0
    assert any(fs["mountpoint"] == "/" for fs in data["filesystems"])
    assert any("192.168.122.42" in ip for iface in data["interfaces"] for ip in iface["ip_addresses"])

    shutoff = client.get("/api/v1/vms/debian-db-01/guest-agent", headers=viewer_h)
    assert shutoff.status_code == 200
    assert shutoff.json()["available"] is False
    assert "démarrée" in shutoff.json()["reason"]


def test_guest_agent_exec_rbac_and_audit(client):
    op_h = _auth_header(client, "operator", "operator123")
    admin_h = _auth_header(client, "admin", "admin123")

    denied = client.post("/api/v1/vms/ubuntu-app-01/guest-agent/exec", headers=op_h, json={"command": "uname -a"})
    assert denied.status_code == 403

    res = client.post("/api/v1/vms/ubuntu-app-01/guest-agent/exec", headers=admin_h, json={"command": "uname -a"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["exited"] is True
    assert body["exit_code"] == 0
    assert "ubuntu-app-01" in body["stdout"]

    logs = client.get("/api/v1/audit/logs?action=GUEST_EXEC", headers=admin_h)
    assert logs.status_code == 200
    assert len(logs.json()) >= 1
    assert "uname -a" in logs.json()[0]["details"]

    shutoff_try = client.post("/api/v1/vms/debian-db-01/guest-agent/exec", headers=admin_h, json={"command": "id"})
    assert shutoff_try.status_code == 409


def test_snapshot_quiesce_flag_and_audit(client):
    op_h = _auth_header(client, "operator", "operator123")
    resp = client.post(
        "/api/v1/vms/ubuntu-app-01/snapshots",
        headers=op_h,
        json={"name": "quiesced-snap", "description": "Avant maj", "quiesce": True},
    )
    assert resp.status_code == 201, resp.text
    logs = client.get("/api/v1/audit/logs?action=SNAPSHOT_CREATE", headers=op_h).json()
    assert any("quiesce=True" in entry["details"] for entry in logs)


def test_libvirt_native_qga_and_fsfreeze_always_thaws():
    drv = LibvirtNativeDriver(uri="qemu:///system")
    fake_dom = MagicMock()
    fake_dom.isActive.return_value = True
    fake_dom.state.return_value = (1, 0)
    fake_dom.snapshotCreateXML.side_effect = RuntimeError("snapshot disk busy")

    fake_conn = MagicMock()
    fake_conn.isAlive.return_value = True
    fake_conn.lookupByName.return_value = fake_dom

    def fake_qga(_dom, payload_json, _timeout, _flags):
        req = json.loads(payload_json)
        ex = req["execute"]
        if ex == "guest-ping":
            return json.dumps({"return": {}})
        if ex == "guest-get-host-name":
            return json.dumps({"return": {"host-name": "deb13"}})
        if ex == "guest-get-osinfo":
            return json.dumps({"return": {"name": "debian", "pretty-name": "Debian 12", "kernel-release": "6.1.0"}})
        if ex == "guest-get-fsinfo":
            return json.dumps({"return": [{"name": "vda1", "mountpoint": "/", "type": "ext4", "total-bytes": 10 * 1024**3, "used-bytes": 2 * 1024**3}]})
        if ex == "guest-network-get-interfaces":
            return json.dumps({"return": [{"name": "eth0", "hardware-address": "52:54:00:b5:dd:36", "ip-addresses": [{"ip-address": "192.168.122.246", "prefix": 24}]}]})
        if ex == "guest-get-users":
            return json.dumps({"return": [{"user": "debian"}]})
        if ex == "guest-file-open":
            return json.dumps({"return": 42})
        if ex == "guest-file-read":
            txt = "MemTotal:       1024000 kB\nMemAvailable:    512000 kB\n" if req else ""
            return json.dumps({"return": {"buf-b64": base64.b64encode(txt.encode()).decode()}})
        if ex == "guest-file-close":
            return json.dumps({"return": {}})
        if ex == "guest-exec":
            return json.dumps({"return": {"pid": 777}})
        if ex == "guest-exec-status":
            return json.dumps({"return": {"exited": True, "exitcode": 0, "out-data": base64.b64encode(b"ok\n").decode()}})
        return json.dumps({"return": {}})

    fake_libvirt_qemu = SimpleNamespace(qemuAgentCommand=fake_qga)
    fake_libvirt = SimpleNamespace(VIR_DOMAIN_XML_SECURE=1)

    with patch.object(drv, "_get_conn", return_value=fake_conn):
        with patch.dict(sys.modules, {"libvirt": fake_libvirt, "libvirt_qemu": fake_libvirt_qemu}):
            info = drv.get_guest_agent_info("deb13")
            assert info["available"] is True
            assert info["hostname"] == "deb13"
            assert info["memory_total_mb"] == 1000.0
            assert info["memory_used_percent"] == 50.0
            assert info["filesystems"][0]["usage_percent"] == 20.0

            exec_res = drv.guest_exec("deb13", path="/bin/sh", args=["-c", "echo ok"])
            assert exec_res["exit_code"] == 0
            assert exec_res["stdout"] == "ok\n"

            try:
                drv.create_snapshot("deb13", "snap-err", quiesce=True)
                assert False, "Expected snapshotCreateXML error"
            except RuntimeError:
                pass
            fake_dom.fsFreeze.assert_called_once()
            fake_dom.fsThaw.assert_called_once()
