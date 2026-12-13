"""Tests for VM lifecycle, sensitive confirmations, snapshots, and config persistence."""

from tests.conftest import login_headers


def test_vm_lifecycle_and_snapshots(client):
    admin_h = login_headers(client, "admin", "admin123")
    op_h = login_headers(client, "operator", "operator123")

    # Create VM
    create_resp = client.post(
        "/api/v1/vms",
        headers=admin_h,
        json={
            "name": "app-test-01",
            "vcpus": 2,
            "memory_mb": 1024,
            "disk_gb": 10,
            "pool_name": "default",
            "network_name": "default",
            "description": "VM de test",
        },
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["state"] == "shutoff"

    # Duplicate VM returns 409
    dup_resp = client.post(
        "/api/v1/vms",
        headers=admin_h,
        json={"name": "app-test-01", "vcpus": 1, "memory_mb": 512, "disk_gb": 5},
    )
    assert dup_resp.status_code == 409

    # Config saved in SQLite
    configs = client.get("/api/v1/audit/configs", headers=admin_h).json()
    assert any(c["vm_name"] == "app-test-01" and c["has_xml_backup"] for c in configs)

    # Start -> Pause -> Resume -> Reboot
    assert client.post("/api/v1/vms/app-test-01/start", headers=op_h).json()["state"] == "running"
    assert client.post("/api/v1/vms/app-test-01/suspend", headers=op_h).json()["state"] == "paused"
    assert client.post("/api/v1/vms/app-test-01/resume", headers=op_h).json()["state"] == "running"
    assert client.post("/api/v1/vms/app-test-01/reboot", headers=op_h).status_code == 200

    # Snapshot create & revert (requires exact confirmation)
    snap_resp = client.post(
        "/api/v1/vms/app-test-01/snapshots",
        headers=op_h,
        json={"name": "before-patch", "description": "Clean state"},
    )
    assert snap_resp.status_code == 201

    bad_revert = client.post(
        "/api/v1/vms/app-test-01/snapshots/before-patch/revert",
        headers=op_h,
        json={"confirm_name": "wrong-name"},
    )
    assert bad_revert.status_code == 400

    good_revert = client.post(
        "/api/v1/vms/app-test-01/snapshots/before-patch/revert",
        headers=op_h,
        json={"confirm_name": "before-patch"},
    )
    assert good_revert.status_code == 200

    # Force off requires confirmation
    assert (
        client.post(
            "/api/v1/vms/app-test-01/destroy",
            headers=op_h,
            json={"confirm_name": "wrong"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/vms/app-test-01/destroy",
            headers=op_h,
            json={"confirm_name": "app-test-01"},
        ).json()["state"]
        == "shutoff"
    )

    # Delete VM requires admin + exact confirmation
    assert (
        client.post(
            "/api/v1/vms/app-test-01/delete",
            headers=admin_h,
            json={"confirm_name": "app-test-01", "delete_storage": True},
        ).status_code
        == 204
    )
    assert client.get("/api/v1/vms/app-test-01", headers=admin_h).status_code == 404
