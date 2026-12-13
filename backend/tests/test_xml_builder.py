"""Tests for libvirt XML builders and parsers."""

from app.drivers.xml_builder import (
    build_domain_xml,
    build_network_xml,
    build_snapshot_xml,
    build_volume_xml,
    parse_domain_xml,
    parse_network_xml,
    parse_snapshot_xml,
)


def test_domain_xml_roundtrip_and_escaping():
    xml = build_domain_xml(
        name="vm-test-01",
        vcpus=4,
        memory_mb=4096,
        disk_path="/var/lib/libvirt/images/vm-test-01.qcow2",
        network_name="default",
        iso_path="/var/lib/libvirt/images/ubuntu.iso",
        description="Serveur <test> & validation",
    )
    parsed = parse_domain_xml(xml)
    assert parsed["name"] == "vm-test-01"
    assert parsed["vcpus"] == 4
    assert parsed["memory_mb"] == 4096
    assert parsed["description"] == "Serveur <test> & validation"
    assert len(parsed["disks"]) == 2
    assert parsed["disks"][0]["bus"] == "virtio"
    assert parsed["disks"][1]["device"] == "sda"
    assert parsed["interfaces"][0]["network"] == "default"


def test_network_xml_roundtrip():
    xml = build_network_xml(
        name="lan-lab",
        forward_mode="nat",
        bridge_name="virbr10",
        subnet_ip="10.20.0.1",
        netmask="255.255.255.0",
        dhcp_start="10.20.0.50",
        dhcp_end="10.20.0.150",
    )
    parsed = parse_network_xml(xml)
    assert parsed["name"] == "lan-lab"
    assert parsed["bridge"] == "virbr10"
    assert parsed["forward_mode"] == "nat"
    assert parsed["dhcp_start"] == "10.20.0.50"
    assert parsed["dhcp_end"] == "10.20.0.150"


def test_volume_and_snapshot_xml():
    vol_xml = build_volume_xml("disk1.qcow2", 30, "qcow2")
    assert "<capacity unit='G'>30</capacity>" in vol_xml
    assert "<format type='qcow2'/>" in vol_xml

    snap_xml = build_snapshot_xml("snap-01", "Avant mise à jour")
    parsed_snap = parse_snapshot_xml(snap_xml)
    assert parsed_snap["name"] == "snap-01"
    assert parsed_snap["description"] == "Avant mise à jour"
