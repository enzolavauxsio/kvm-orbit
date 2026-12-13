"""Factory returning the configured HypervisorDriver singleton."""

from functools import lru_cache

from ..config import get_settings
from .base import HypervisorDriver
from .libvirt_native import LibvirtNativeDriver
from .mock_driver import MockKVMDriver
from .ssh_virsh import SSHVirshDriver


@lru_cache
def get_driver() -> HypervisorDriver:
    settings = get_settings()
    if settings.kvm_driver == "mock":
        return MockKVMDriver()
    if settings.kvm_driver == "libvirt":
        return LibvirtNativeDriver(uri=settings.kvm_libvirt_uri)
    return SSHVirshDriver(
        host=settings.kvm_ssh_host,
        port=settings.kvm_ssh_port,
        username=settings.kvm_ssh_user,
        key_path=settings.kvm_ssh_key_path,
        password=settings.kvm_ssh_password,
        libvirt_uri=settings.kvm_libvirt_uri,
    )
