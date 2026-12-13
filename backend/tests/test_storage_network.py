"""Tests for storage pools/volumes and virtual network management."""

from tests.conftest import login_headers


def test_storage_volume_crud(client):
    admin_h = login_headers(client, "admin", "admin123")

    pools = client.get("/api/v1/storage/pools", headers=admin_h).json()
    assert len(pools) >= 1

    vol = client.post(
        "/api/v1/storage/pools/default/volumes",
        headers=admin_h,
        json={"name": "extra-data.qcow2", "capacity_gb": 15, "format": "qcow2"},
    )
    assert vol.status_code == 201
    assert vol.json()["capacity_gb"] == 15.0

    # Wrong confirmation rejected
    assert (
        client.post(
            "/api/v1/storage/pools/default/volumes/extra-data.qcow2/delete",
            headers=admin_h,
            json={"confirm_name": "bad"},
        ).status_code
        == 400
    )
    # Valid confirmation deletes volume
    assert (
        client.post(
            "/api/v1/storage/pools/default/volumes/extra-data.qcow2/delete",
            headers=admin_h,
            json={"confirm_name": "extra-data.qcow2"},
        ).status_code
        == 204
    )


def test_network_crud(client):
    admin_h = login_headers(client, "admin", "admin123")
    op_h = login_headers(client, "operator", "operator123")

    net = client.post(
        "/api/v1/networks",
        headers=admin_h,
        json={
            "name": "lan-test",
            "forward_mode": "isolated",
            "subnet_ip": "10.99.0.1",
            "netmask": "255.255.255.0",
            "dhcp_start": "10.99.0.10",
            "dhcp_end": "10.99.0.50",
            "autostart": True,
        },
    )
    assert net.status_code == 201
    assert net.json()["active"] is True

    assert client.post("/api/v1/networks/lan-test/stop", headers=op_h).json()["active"] is False
    assert client.post("/api/v1/networks/lan-test/start", headers=op_h).json()["active"] is True

    assert (
        client.post(
            "/api/v1/networks/lan-test/delete",
            headers=admin_h,
            json={"confirm_name": "lan-test"},
        ).status_code
        == 204
    )
