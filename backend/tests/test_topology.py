"""Tests for the live network topology graph API endpoint."""


def _auth_header(client, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_topology_requires_auth_and_returns_graph(client):
    unauth = client.get("/api/v1/networks/topology")
    assert unauth.status_code == 401

    headers = _auth_header(client, "viewer", "viewer123")
    resp = client.get("/api/v1/networks/topology", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["host"]["hostname"] == "kvm-node-mock"
    assert data["host"]["driver_mode"] == "mock"
    assert any(n["name"] == "default" for n in data["networks"])
    assert any(vm["name"] == "ubuntu-app-01" for vm in data["vms"])
    assert any(l["source_type"] == "host" and l["target_id"] == "default" for l in data["links"])
    assert any(l["source_type"] == "network" and l["source_id"] == "default" and l["target_id"] == "ubuntu-app-01" for l in data["links"])
    assert isinstance(data["forwards"], list)


def test_topology_reflects_multi_nic_and_telemetry(client):
    admin_h = _auth_header(client, "admin", "admin123")
    op_h = _auth_header(client, "operator", "operator123")

    # Create an isolated second network
    net_resp = client.post(
        "/api/v1/networks",
        headers=admin_h,
        json={
            "name": "lan-topo",
            "forward_mode": "isolated",
            "subnet_ip": "192.168.210.1",
            "netmask": "255.255.255.0",
            "dhcp_start": "192.168.210.10",
            "dhcp_end": "192.168.210.100",
        },
    )
    assert net_resp.status_code == 201, net_resp.text

    # Attach a second NIC to shutoff VM debian-db-01
    nic_resp = client.post(
        "/api/v1/vms/debian-db-01/interfaces",
        headers=admin_h,
        json={"network_name": "lan-topo", "model": "virtio"},
    )
    assert nic_resp.status_code == 200, nic_resp.text

    # Trigger two telemetry collections so differential rates exist
    assert client.post("/api/v1/monitoring/collect-now", headers=op_h).status_code == 200
    assert client.post("/api/v1/monitoring/collect-now", headers=op_h).status_code == 200

    topo_resp = client.get("/api/v1/networks/topology", headers=admin_h)
    assert topo_resp.status_code == 200, topo_resp.text
    topo = topo_resp.json()

    lan_topo = next(n for n in topo["networks"] if n["name"] == "lan-topo")
    assert lan_topo["forward_mode"] == "isolated"
    assert lan_topo["vm_count"] >= 1

    db_vm = next(v for v in topo["vms"] if v["name"] == "debian-db-01")
    assert len(db_vm["interfaces"]) == 2
    db_links = [l for l in topo["links"] if l["source_type"] == "network" and l["target_id"] == "debian-db-01"]
    assert {l["source_id"] for l in db_links} == {"default", "lan-topo"}

    app_vm = next(v for v in topo["vms"] if v["name"] == "ubuntu-app-01")
    assert app_vm["state"] == "running"
    assert isinstance(app_vm["net_rx_kbps"], float)
    app_link = next(l for l in topo["links"] if l["source_type"] == "network" and l["target_id"] == "ubuntu-app-01")
    assert app_link["active"] is True
    assert app_link["ip_address"] == "192.168.122.42"
