"""Tests for authentication, JWT, RBAC enforcement, and audit logging of denied actions."""

from tests.conftest import login_headers


def test_unauthenticated_rejected(client):
    resp = client.get("/api/v1/vms")
    assert resp.status_code == 401


def test_invalid_login_recorded_in_audit(client):
    resp = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert resp.status_code == 401

    headers = login_headers(client, "admin", "admin123")
    logs = client.get("/api/v1/audit/logs?status=denied", headers=headers).json()
    assert any(log["action"] == "LOGIN" and log["status"] == "denied" for log in logs)


def test_rbac_hierarchy_enforced(client):
    viewer_h = login_headers(client, "viewer", "viewer123")
    operator_h = login_headers(client, "operator", "operator123")
    admin_h = login_headers(client, "admin", "admin123")

    # Viewer can read inventory
    assert client.get("/api/v1/vms", headers=viewer_h).status_code == 200

    # Viewer cannot start a VM (requires operator)
    denied = client.post("/api/v1/vms/debian-db-01/start", headers=viewer_h)
    assert denied.status_code == 403

    # Operator can start a VM, but cannot create or delete a VM (requires admin)
    assert client.post("/api/v1/vms/debian-db-01/start", headers=operator_h).status_code == 200
    assert (
        client.post(
            "/api/v1/vms",
            headers=operator_h,
            json={"name": "op-vm", "vcpus": 1, "memory_mb": 512, "disk_gb": 5},
        ).status_code
        == 403
    )

    # Admin can manage users
    user_resp = client.post(
        "/api/v1/auth/users",
        headers=admin_h,
        json={"username": "alice", "full_name": "Alice", "password": "secret123", "role": "operator"},
    )
    assert user_resp.status_code == 201
    assert user_resp.json()["role"] == "operator"
