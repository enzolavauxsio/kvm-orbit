"""Abstract HypervisorDriver contract and domain exceptions."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class DriverError(Exception):
    """Base exception for hypervisor driver errors."""


class HypervisorConnectionError(DriverError):
    """Raised when the hypervisor cannot be reached or authenticated."""


class ResourceNotFoundError(DriverError):
    """Raised when a requested VM, pool, volume, network, or snapshot does not exist."""


class ResourceAlreadyExistsError(DriverError):
    """Raised when creating a resource that already exists."""


class InvalidStateTransitionError(DriverError):
    """Raised when an operation is invalid for the current resource state."""


@dataclass
class RawVMCounters:
    name: str
    state: str
    vcpus: int
    memory_total_mb: float
    memory_used_mb: float
    cpu_time_ns: int
    disk_read_bytes: int
    disk_write_bytes: int
    net_rx_bytes: int
    net_tx_bytes: int


@dataclass
class RawHostCounters:
    hostname: str
    cpu_cores: int
    cpu_busy_ticks: int
    cpu_total_ticks: int
    memory_total_mb: float
    memory_used_mb: float
    vms: list[RawVMCounters] = field(default_factory=list)


class HypervisorDriver(ABC):
    """Contract implemented by SSH+virsh, native libvirt, and mock drivers."""

    driver_mode: str = "abstract"

    @abstractmethod
    def get_host_info(self) -> dict:
        ...

    @abstractmethod
    def list_vms(self) -> list[dict]:
        ...

    @abstractmethod
    def get_vm(self, name: str) -> dict:
        ...

    @abstractmethod
    def create_vm(
        self,
        *,
        name: str,
        vcpus: int,
        memory_mb: int,
        disk_gb: int,
        pool_name: str,
        network_name: str,
        iso_path: str = "",
        description: str = "",
        autostart: bool = False,
        graphics_type: str = "both",
        keymap: str = "fr",
        backing_image_path: str = "",
        cloud_init_iso_path: str = "",
    ) -> dict:
        ...

    @abstractmethod
    def start_vm(self, name: str) -> dict:
        ...

    @abstractmethod
    def shutdown_vm(self, name: str) -> dict:
        ...

    @abstractmethod
    def destroy_vm(self, name: str) -> dict:
        ...

    @abstractmethod
    def reboot_vm(self, name: str) -> dict:
        ...

    @abstractmethod
    def suspend_vm(self, name: str) -> dict:
        ...

    @abstractmethod
    def resume_vm(self, name: str) -> dict:
        ...

    @abstractmethod
    def delete_vm(self, name: str, *, delete_storage: bool = False) -> None:
        ...

    @abstractmethod
    def update_vm_resources(
        self, name: str, *, vcpus: int | None = None, memory_mb: int | None = None, autostart: bool | None = None
    ) -> dict:
        ...

    @abstractmethod
    def attach_disk(
        self, name: str, *, pool_name: str, vol_name: str = "", capacity_gb: int = 10, bus: str = "virtio"
    ) -> dict:
        ...

    @abstractmethod
    def detach_disk(self, name: str, device: str) -> dict:
        ...

    @abstractmethod
    def set_cdrom(self, name: str, iso_path: str) -> dict:
        ...

    @abstractmethod
    def attach_interface(self, name: str, *, network_name: str, model: str = "virtio") -> dict:
        ...

    @abstractmethod
    def detach_interface(self, name: str, mac: str) -> dict:
        ...

    @abstractmethod
    def clone_vm(self, name: str, *, new_name: str, description: str = "", linked_clone: bool = True) -> dict:
        ...

    @abstractmethod
    def list_snapshots(self, vm_name: str) -> list[dict]:
        ...

    @abstractmethod
    def create_snapshot(self, vm_name: str, snap_name: str, description: str = "", *, quiesce: bool = False) -> dict:
        ...

    @abstractmethod
    def get_guest_agent_info(self, vm_name: str) -> dict:
        ...

    @abstractmethod
    def guest_exec(
        self, vm_name: str, *, path: str, args: list[str] | None = None, timeout_seconds: int = 15
    ) -> dict:
        ...

    @abstractmethod
    def revert_snapshot(self, vm_name: str, snap_name: str) -> dict:
        ...

    @abstractmethod
    def delete_snapshot(self, vm_name: str, snap_name: str) -> None:
        ...

    @abstractmethod
    def list_storage_pools(self) -> list[dict]:
        ...

    @abstractmethod
    def create_volume(self, pool_name: str, vol_name: str, capacity_gb: int, fmt: str = "qcow2") -> dict:
        ...

    @abstractmethod
    def delete_volume(self, pool_name: str, vol_name: str) -> None:
        ...

    @abstractmethod
    def list_networks(self) -> list[dict]:
        ...

    @abstractmethod
    def create_network(
        self,
        *,
        name: str,
        forward_mode: str,
        bridge_name: str,
        subnet_ip: str,
        netmask: str,
        dhcp_start: str,
        dhcp_end: str,
        autostart: bool,
    ) -> dict:
        ...

    @abstractmethod
    def start_network(self, name: str) -> dict:
        ...

    @abstractmethod
    def stop_network(self, name: str) -> dict:
        ...

    @abstractmethod
    def delete_network(self, name: str) -> None:
        ...

    @abstractmethod
    def collect_raw_stats(self) -> RawHostCounters:
        ...

    @abstractmethod
    def open_graphics_socket(self, vm_name: str, protocol: str = "vnc"):
        """Return a connected blocking stream/socket to the running VM's VNC or SPICE server."""
        ...

    @abstractmethod
    def ensure_base_image(self, pool_name: str, vol_name: str, source_url: str) -> dict:
        """Ensure a cloud base image exists as a volume in pool_name, downloading if missing."""
        ...

    @abstractmethod
    def create_cloud_init_iso(self, pool_name: str, iso_name: str, user_data: str, meta_data: str) -> dict:
        """Build and store a NoCloud cidata ISO volume in pool_name."""
        ...
