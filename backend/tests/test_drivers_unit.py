"""Unit tests for SSHVirshDriver and LibvirtNativeDriver using mocks (no live hypervisor required)."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.drivers.base import InvalidStateTransitionError, ResourceNotFoundError
from app.drivers.libvirt_native import LibvirtNativeDriver
from app.drivers.ssh_virsh import SSHVirshDriver
from app.drivers.xml_builder import build_domain_xml


SAMPLE_XML = build_domain_xml(
    name="deb-test",
    vcpus=2,
    memory_mb=2048,
    disk_path="/var/lib/libvirt/images/deb-test.qcow2",
    network_name="default",
)


def test_ssh_driver_host_info_and_domstats_parsing():
    drv = SSHVirshDriver(host="10.0.0.5", username="tp", password="secret")

    responses = {
        "hostname;": "tp-Virtual-Machine\n---\nx86_64\n---\n4\n---\n8192 4096\n---\n3600\n---\nAMD Ryzen 7\n---\nlibvirt 9.0",
        "list --all --name": "deb-test\nalpine\n",
        "domstats": "Domain: 'deb-test'\n  state.state=1\n  vcpu.current=2\n  balloon.maximum=2097152\nDomain: 'alpine'\n  state.state=5\n  vcpu.current=1\n  balloon.maximum=524288\n",
        "list --autostart --name": "deb-test\n",
        "dominfo 'deb-test'": "Id: 2\nName: deb-test\nUUID: 11111111-2222-3333-4444-555555555555\nState: running\nCPU(s): 2\nMax memory: 2097152 KiB\nAutostart: enable\n",
        "dominfo 'alpine'": "Id: -\nName: alpine\nUUID: 66666666-7777-8888-9999-aaaaaaaaaaaa\nState: shut off\nCPU(s): 1\nMax memory: 524288 KiB\nAutostart: disable\n",
        "dumpxml 'deb-test'": SAMPLE_XML,
        "dumpxml 'alpine'": SAMPLE_XML.replace("<name>deb-test</name>", "<name>alpine</name>"),
    }

    def fake_run(cmd: str, *, check: bool = True, timeout: int = 20) -> str:
        for key, val in responses.items():
            if key in cmd:
                return val
        return ""

    with patch.object(drv, "_run", side_effect=fake_run):
        info = drv.get_host_info()
        assert info["hostname"] == "tp-Virtual-Machine"
        assert info["cpu_cores"] == 4
        assert info["memory_total_mb"] == 8192
        assert info["active_vms"] == 1
        assert info["total_vms"] == 2


def test_ssh_driver_error_mapping_and_resize_guard():
    drv = SSHVirshDriver(host="10.0.0.5", username="tp", password="secret")

    # Simulate _run handling exit errors through Paramiko mock
    mock_client = MagicMock()
    mock_stdout = MagicMock()
    mock_stderr = MagicMock()
    mock_stdout.channel.recv_exit_status.return_value = 1
    mock_stdout.read.return_value = b""
    mock_stderr.read.return_value = b"error: Domain not found: no domain with matching name 'ghost'"
    mock_client.exec_command.return_value = (None, mock_stdout, mock_stderr)

    with patch.object(drv, "_ensure_connected", return_value=mock_client):
        with pytest.raises(ResourceNotFoundError):
            drv._virsh("dominfo ghost")

    # Resize must reject running VMs before redefining XML
    with patch.object(drv, "get_vm", return_value={"name": "deb-test", "state": "running"}):
        with pytest.raises(InvalidStateTransitionError):
            drv.update_vm_resources("deb-test", vcpus=4)


def test_libvirt_native_driver_get_vm_and_lifecycle():
    drv = LibvirtNativeDriver(uri="qemu:///system")

    fake_dom = MagicMock()
    fake_dom.name.return_value = "deb-test"
    fake_dom.UUIDString.return_value = "11111111-2222-3333-4444-555555555555"
    fake_dom.isActive.return_value = True
    fake_dom.state.return_value = (1, 0)
    fake_dom.autostart.return_value = 1
    fake_dom.info.return_value = [1, 2097152, 2097152, 2, 123456789]
    fake_dom.XMLDesc.return_value = SAMPLE_XML
    fake_dom.interfaceAddresses.return_value = {}

    fake_conn = MagicMock()
    fake_conn.isAlive.return_value = True
    fake_conn.getHostname.return_value = "kvm-node-01"
    fake_conn.getLibVersion.return_value = 9000000
    fake_conn.getVersion.return_value = 7002000
    fake_conn.getInfo.return_value = ["x86_64", 16384, 8, 3600, 1, 1, 4, 2]
    fake_conn.getFreeMemory.return_value = 8192 * 1024 * 1024
    fake_conn.lookupByName.return_value = fake_dom
    fake_conn.listAllDomains.return_value = [fake_dom]

    fake_libvirt = SimpleNamespace(
        VIR_DOMAIN_XML_SECURE=1,
        VIR_DOMAIN_XML_INACTIVE=2,
        VIR_DOMAIN_INTERFACE_ADDRESSES_SRC_LEASE=0,
        open=lambda uri: fake_conn,
    )

    with patch.dict(sys.modules, {"libvirt": fake_libvirt}):
        with patch.object(drv, "_read_proc_mem_mb", return_value=(16384, 8192)):
            host = drv.get_host_info()
            assert host["hostname"] == "kvm-node-01"
            assert host["driver_mode"] == "libvirt"
            assert host["active_vms"] == 1

            vm = drv.get_vm("deb-test")
            assert vm["name"] == "deb-test"
            assert vm["state"] == "running"
            assert vm["vcpus"] == 2
            assert vm["autostart"] is True

            # Calling start on already active VM must raise InvalidStateTransitionError
            with pytest.raises(InvalidStateTransitionError):
                drv.start_vm("deb-test")
