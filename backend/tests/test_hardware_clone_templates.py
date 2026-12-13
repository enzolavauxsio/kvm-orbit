"""Tests for VM hardware editing (CPU/RAM/Disk/CDROM/NIC), cloning, and custom template management."""

from tests.conftest import login_headers


def test_vm_hardware_editing_and_state_guards(client):
    admin_h = login_headers(client, "admin", "admin123")
    op_h = login_headers(client, "operator", "operator123")

    # Cannot resize running VM (ubuntu-app-01 is running in mock)
    running_resize = client.patch(
        "/api/v1/vms/ubuntu-app-01/resources",
        headers=admin_h,
        json={"vcpus": 4, "memory_mb": 4096},
    )
    assert running_resize.status_code == 409

    # Shutoff VM debian-db-01 can be resized
    ok_resize = client.patch(
        "/api/v1/vms/debian-db-01/resources",
        headers=admin_h,
        json={"vcpus": 6, "memory_mb": 6144, "autostart": True},
    )
    assert ok_resize.status_code == 200
    data = ok_resize.json()
    assert data["vcpus"] == 6
    assert data["memory_mb"] == 6144
    assert data["autostart"] is True

    # Attach & detach secondary disk (vdb), protect primary disk vda
    attached = client.post(
        "/api/v1/vms/debian-db-01/disks",
        headers=admin_h,
        json={"pool_name": "default", "capacity_gb": 12, "bus": "virtio"},
    )
    assert attached.status_code == 200
    assert any(d["device"] == "vdb" for d in attached.json()["disks"])

    assert client.delete("/api/v1/vms/debian-db-01/disks/vda", headers=admin_h).status_code == 409
    detached = client.delete("/api/v1/vms/debian-db-01/disks/vdb", headers=admin_h)
    assert detached.status_code == 200
    assert not any(d["device"] == "vdb" for d in detached.json()["disks"])

    # Mount & eject CD-ROM ISO (operator allowed)
    mounted = client.post(
        "/api/v1/vms/debian-db-01/cdrom",
        headers=op_h,
        json={"iso_path": "/var/lib/libvirt/images/alpine.iso"},
    )
    assert mounted.status_code == 200
    assert any(d["source"] == "/var/lib/libvirt/images/alpine.iso" for d in mounted.json()["disks"])

    ejected = client.post("/api/v1/vms/debian-db-01/cdrom", headers=op_h, json={"iso_path": ""})
    assert ejected.status_code == 200
    assert not any(d["source"] == "/var/lib/libvirt/images/alpine.iso" for d in ejected.json()["disks"])

    # Attach & detach second NIC
    nic_added = client.post(
        "/api/v1/vms/debian-db-01/interfaces",
        headers=admin_h,
        json={"network_name": "default", "model": "e1000"},
    )
    assert nic_added.status_code == 200
    assert len(nic_added.json()["interfaces"]) == 2
    new_mac = nic_added.json()["interfaces"][1]["mac"]

    nic_removed = client.delete(f"/api/v1/vms/debian-db-01/interfaces/{new_mac}", headers=admin_h)
    assert nic_removed.status_code == 200
    assert len(nic_removed.json()["interfaces"]) == 1


def test_vm_cloning_and_template_crud(client):
    admin_h = login_headers(client, "admin", "admin123")

    # Cannot clone running VM
    assert (
        client.post(
            "/api/v1/vms/ubuntu-app-01/clone",
            headers=admin_h,
            json={"new_name": "ubuntu-clone", "linked_clone": True},
        ).status_code
        == 409
    )

    # Clone shutoff VM debian-db-01
    src = client.get("/api/v1/vms/debian-db-01", headers=admin_h).json()
    cloned_resp = client.post(
        "/api/v1/vms/debian-db-01/clone",
        headers=admin_h,
        json={"new_name": "debian-db-clone", "description": "Clone staging", "linked_clone": True},
    )
    assert cloned_resp.status_code == 201, cloned_resp.text
    cloned = cloned_resp.json()
    assert cloned["name"] == "debian-db-clone"
    assert cloned["uuid"] != src["uuid"]
    assert cloned["interfaces"][0]["mac"] != src["interfaces"][0]["mac"]
    assert cloned["disks"][0]["source"] != src["disks"][0]["source"]

    # Custom template create, prepare, delete + builtin protection
    assert client.delete("/api/v1/templates/alpine-3.20-cloud", headers=admin_h).status_code == 400

    tpl = client.post(
        "/api/v1/templates",
        headers=admin_h,
        json={
            "name": "rocky-9-custom",
            "display_name": "Rocky Linux 9 Cloud",
            "os_family": "linux",
            "description": "Image Rocky",
            "base_image_url": "https://example.org/rocky9.qcow2",
            "base_image_volume": "base-rocky-9.qcow2",
            "default_vcpus": 2,
            "default_memory_mb": 2048,
            "default_disk_gb": 10,
            "default_username": "rocky",
            "default_packages": "curl",
        },
    )
    assert tpl.status_code == 201
    prep = client.post("/api/v1/templates/rocky-9-custom/prepare?pool_name=default", headers=admin_h)
    assert prep.status_code == 200
    assert prep.json()["cached"] is False
    prep_cached = client.post("/api/v1/templates/rocky-9-custom/prepare?pool_name=default", headers=admin_h)
    assert prep_cached.json()["cached"] is True

    assert client.delete("/api/v1/templates/rocky-9-custom", headers=admin_h).status_code == 204
