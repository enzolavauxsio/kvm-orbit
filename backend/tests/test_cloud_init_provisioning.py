"""Tests for Cloud-Init templates, YAML generation, and instant VM provisioning."""

from app.services.cloud_init import build_cloud_init_meta_data, build_cloud_init_user_data
from tests.conftest import login_headers


def test_cloud_init_yaml_generation():
    ud = build_cloud_init_user_data(
        vm_name="web-node-01",
        username="devops",
        password="secret",
        ssh_key="ssh-ed25519 AAAA_TEST_KEY user@host",
        packages=["curl", "htop", "bad;rm -rf"],
        keymap="fr",
        os_family="alpine",
    )
    assert "#cloud-config" in ud
    assert 'hostname: "web-node-01"' in ud
    assert 'name: "devops"' in ud
    assert 'plain_text_passwd: "secret"' in ud
    assert "ssh_pwauth: true" in ud
    assert "layout: fr" in ud
    assert '"curl"' in ud
    assert "rm -rf" not in ud
    assert "setup-keymap fr fr-azerty" in ud

    md = build_cloud_init_meta_data("web-node-01", "12345")
    assert "instance-id: iid-web-node-01-12345" in md
    assert "local-hostname: web-node-01" in md


def test_instant_provisioning_api_flow(client):
    admin_h = login_headers(client, "admin", "admin123")
    op_h = login_headers(client, "operator", "operator123")

    # Built-in templates seeded
    tpls = client.get("/api/v1/templates", headers=admin_h)
    assert tpls.status_code == 200
    names = [t["name"] for t in tpls.json()]
    assert "alpine-3.20-cloud" in names

    # Operator cannot provision (requires admin)
    denied = client.post(
        "/api/v1/vms/provision",
        headers=op_h,
        json={"name": "ci-denied", "template_name": "alpine-3.20-cloud", "ci_username": "alpine"},
    )
    assert denied.status_code == 403

    # Admin provisions and auto-starts VM
    prov = client.post(
        "/api/v1/vms/provision",
        headers=admin_h,
        json={
            "name": "ci-alpine-01",
            "template_name": "alpine-3.20-cloud",
            "vcpus": 1,
            "memory_mb": 512,
            "disk_gb": 4,
            "pool_name": "default",
            "network_name": "default",
            "ci_username": "alpine",
            "ci_password": "testpassword",
            "ci_packages": ["curl", "htop"],
            "auto_start_now": True,
        },
    )
    assert prov.status_code == 201, prov.text
    vm = prov.json()
    assert vm["state"] == "running"
    assert any(d["source"].endswith("ci-alpine-01-cidata.iso") for d in vm["disks"])

    # Audit log recorded provisioning
    logs = client.get("/api/v1/audit/logs?action=VM_PROVISION_CLOUDINIT", headers=admin_h).json()
    assert any(l["target_id"] == "ci-alpine-01" and l["status"] == "success" for l in logs)
