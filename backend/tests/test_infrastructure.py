from xml.etree import ElementTree as ET
from unittest.mock import Mock
import pytest
from pydantic import ValidationError
from app.infrastructure.schemas import AddressSpec, HostBridgeSpec, NetworkSpec, NICSpec, Reservation
from app.infrastructure.service import InfrastructureService, network_spec, network_xml
from app.infrastructure.storage_safety import assert_volume_unused
from app.infrastructure.guest_network import render_networkd
from app.drivers.base import DriverError
from tests.conftest import login_headers


def test_network_xml_has_only_the_services_for_its_mode():
    for mode in ("nat", "isolated", "route", "bridge", "direct"):
        spec = NetworkSpec(name="test-net", mode=mode, bridge="br0" if mode == "bridge" else "",
                           uplink="eth0" if mode in ("direct", "route") else "")
        root = ET.fromstring(network_xml(spec))
        parsed = network_spec(root)
        assert parsed["mode"] == mode
        assert NetworkSpec(**parsed).mode == mode
        if mode in ("bridge", "direct"):
            assert root.find("ip") is None
            assert root.find("dns") is None
        else:
            assert root.find("./ip/dhcp/range").get("start") == spec.dhcp_start
    isolated = ET.fromstring(network_xml(NetworkSpec(name="private", mode="isolated", dhcp=False)))
    assert isolated.find("forward") is None
    assert isolated.find("./ip/dhcp") is None


@pytest.mark.parametrize("extra", [
    {"dhcp_start": "10.40.0.200", "dhcp_end": "10.40.0.100"},
    {"dhcp_start": "10.40.0.1"},
    {"dhcp_end": "10.41.0.200"},
    {"cidr": "10.40.0.0/24"},
    {"reservations": [{"mac": "52:54:00:00:00:01", "ip": "10.40.0.1"}]},
    {"reservations": [{"mac": "52:54:00:00:00:01", "ip": "10.40.0.20"},
                      {"mac": "52:54:00:00:00:02", "ip": "10.40.0.20"}]},
])
def test_bad_address_plans_are_rejected(extra):
    with pytest.raises(ValidationError):
        NetworkSpec(name="invalid", **extra)


def test_reservations_roundtrip_and_mac_validation():
    reservation = Reservation(mac="52:54:00:AA:BB:CC", ip="10.40.0.20", hostname="server")
    spec = NetworkSpec(name="reserved", reservations=[reservation])
    assert network_spec(ET.fromstring(network_xml(spec)))["reservations"] == [reservation.model_dump()]
    with pytest.raises(ValidationError):
        Reservation(mac="ff:ff:ff:ff:ff:ff", ip="10.40.0.20")
    with pytest.raises(ValidationError):
        NICSpec(network="default", mac="bad")


def test_static_gateway_and_reservation_validation():
    with pytest.raises(ValidationError):
        AddressSpec(mode="static", addresses=["10.1.0.20/24"], gateway="10.2.0.1")
    with pytest.raises(ValidationError):
        AddressSpec(mode="reservation", addresses=["2001:db8::1/64"])
    profile = AddressSpec(mode="static", addresses=["10.1.0.20/24"], gateway="10.1.0.1", dns=["1.1.1.1"])
    rendered = render_networkd("52:54:00:00:00:01", profile.model_dump())
    assert "DHCP=no" in rendered and "Gateway=10.1.0.1" in rendered
    assert "Address=10.1.0.20/24" in rendered


def test_host_bridge_does_not_accept_management_tunnel_or_shell_input():
    for uplink in ("tailscale0", "lo", "eth0;reboot"):
        with pytest.raises(ValidationError):
            HostBridgeSpec(bridge="kotest", uplink=uplink)
    with pytest.raises(ValidationError):
        HostBridgeSpec(bridge="kotest", vlan=4095)
    assert HostBridgeSpec(bridge="kotest", uplink="eth0", vlan=42).vlan == 42


def test_backing_image_cannot_be_attached_writable():
    dom = Mock()
    dom.name.return_value = "guest"
    dom.isActive.return_value = False
    dom.XMLDesc.return_value = """<domain><devices><disk><source file="/images/guest.qcow2"/>
        <backingStore><source file="/images/base.qcow2"/></backingStore></disk></devices></domain>"""
    conn = Mock()
    conn.listAllDomains.return_value = [dom]
    conn.listAllStoragePools.return_value = []
    with pytest.raises(DriverError, match="backing"):
        assert_volume_unused(conn, "/images/base.qcow2")


def test_network_edit_restores_original_definition_after_failure(monkeypatch):
    net = Mock()
    original = network_xml(NetworkSpec(name="lab"))
    net.XMLDesc.return_value = original
    net.autostart.return_value = True
    net.isActive.return_value = True
    conn = Mock()
    conn.networkLookupByName.return_value = net
    conn.networkDefineXML.side_effect = [RuntimeError("new definition failed"), net]
    driver = Mock(driver_mode="libvirt")
    driver._get_conn.return_value = conn
    svc = InfrastructureService(driver, Mock())
    monkeypatch.setattr(svc, "check_network", lambda *args: None)
    monkeypatch.setattr(svc, "attachments", lambda name: [])
    with pytest.raises(RuntimeError):
        svc.save_network(NetworkSpec(name="lab", cidr="10.41.0.1/24", dhcp_start="10.41.0.100", dhcp_end="10.41.0.200"), existing="lab")
    assert conn.networkDefineXML.call_args_list[-1].args[0] == original
    net.setAutostart.assert_called_with(1)


def test_infrastructure_mutations_require_admin(client):
    from app.infrastructure.application import attach_routes
    attach_routes(client.app)
    viewer = login_headers(client, "viewer", "viewer123")
    for path, body in [
        ("/api/v1/infrastructure/networks", {"name": "private"}),
        ("/api/v1/infrastructure/host/bridges", {"bridge": "kotest"}),
        ("/api/v1/infrastructure/vms/test/disks", {"pool": "default"}),
    ]:
        assert client.post(path, headers=viewer, json=body).status_code == 403
    assert client.get("/api/v1/infrastructure/inventory").status_code == 401


def test_seed_normalization_survives_older_application_deployments():
    import yaml
    from app.infrastructure.user_data import normalize_user_data
    for family, shell, group in [("debian", "/bin/bash", "sudo"), ("ubuntu", "/bin/bash", "sudo"), ("alpine", "/bin/sh", "wheel")]:
        original = yaml.safe_dump({"users": [{"name": "tester", "shell": shell, "groups": "wheel,sudo"}],
                                   "keyboard": {"layout": "fr"}})
        normalized = normalize_user_data(original)
        data = yaml.safe_load(normalized)
        assert data["users"][0]["groups"] == [group]
        assert "keyboard" not in data
        assert yaml.safe_load(normalize_user_data(normalized)) == data
