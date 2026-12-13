"""Pydantic schemas for request/response validation."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator
import re


RoleType = Literal["admin", "operator", "viewer"]
VMNamePattern = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,62}$")


# --- Auth & Users ---

class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=3, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    full_name: str = Field(default="", max_length=128)
    password: str = Field(min_length=6, max_length=128)
    role: RoleType = "viewer"

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z0-9_.-]+$", v):
            raise ValueError("Nom d'utilisateur invalide (alphanumérique, ., _, - uniquement)")
        return v


class UserRoleUpdate(BaseModel):
    role: RoleType
    is_active: bool = True


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: RoleType
    is_active: bool
    created_at: datetime
    using_default_password: bool = False

    model_config = {"from_attributes": True}


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=3, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_stronger_password(cls, v: str) -> str:
        if v in ("admin123", "operator123", "viewer123", "password", "12345678"):
            raise ValueError("Choisissez un mot de passe différent des mots de passe initiaux ou triviaux.")
        return v


class DefaultAccountRiskOut(BaseModel):
    username: str
    role: RoleType


class SecurityStatusOut(BaseModel):
    using_default_password: bool
    default_accounts_at_risk: list[DefaultAccountRiskOut] = []
    jwt_default_secret: bool = False


# --- Hypervisor Host ---

class HostInfoOut(BaseModel):
    hostname: str
    driver_mode: str
    libvirt_uri: str
    hypervisor_version: str
    architecture: str
    cpu_model: str
    cpu_cores: int
    memory_total_mb: int
    memory_free_mb: int
    uptime_seconds: int
    connected: bool
    active_vms: int
    total_vms: int


# --- Virtual Machines ---

class VMDiskOut(BaseModel):
    device: str
    source: str
    format: str = "qcow2"
    bus: str = "virtio"


class VMInterfaceOut(BaseModel):
    mac: str
    network: str
    model: str = "virtio"
    ip_address: str | None = None


class VMSummaryOut(BaseModel):
    name: str
    uuid: str
    state: str
    vcpus: int
    memory_mb: int
    autostart: bool = False
    cpu_percent: float = 0.0
    memory_percent: float = 0.0
    networks: list[str] = []


class VMDetailOut(VMSummaryOut):
    os_type: str = "hvm"
    architecture: str = "x86_64"
    description: str = ""
    disks: list[VMDiskOut] = []
    interfaces: list[VMInterfaceOut] = []
    vnc_port: int | None = None
    spice_port: int | None = None
    xml: str = ""


class VMCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=63)
    vcpus: int = Field(ge=1, le=64, default=2)
    memory_mb: int = Field(ge=256, le=262144, default=2048)
    disk_gb: int = Field(ge=1, le=4096, default=20)
    pool_name: str = Field(default="default", min_length=1, max_length=64)
    network_name: str = Field(default="default", min_length=1, max_length=64)
    iso_path: str = Field(default="", max_length=512)
    description: str = Field(default="", max_length=500)
    autostart: bool = False
    graphics_type: Literal["vnc", "spice", "both"] = "both"
    keymap: Literal["fr", "en-us"] = "fr"

    @field_validator("name")
    @classmethod
    def validate_vm_name(cls, v: str) -> str:
        if not VMNamePattern.match(v):
            raise ValueError("Le nom de VM doit contenir 2-63 caractères (lettres, chiffres, ., _, -)")
        return v


class VMTemplateCreate(BaseModel):
    name: str = Field(min_length=2, max_length=64)
    display_name: str = Field(min_length=2, max_length=128)
    os_family: str = Field(default="linux", max_length=32)
    description: str = Field(default="", max_length=500)
    base_image_url: str = Field(min_length=8, max_length=512)
    base_image_volume: str = Field(min_length=3, max_length=128)
    default_vcpus: int = Field(ge=1, le=64, default=1)
    default_memory_mb: int = Field(ge=256, le=262144, default=512)
    default_disk_gb: int = Field(ge=1, le=4096, default=5)
    default_username: str = Field(default="admin", min_length=2, max_length=64)
    default_packages: str = Field(default="", max_length=500)

    @field_validator("name")
    @classmethod
    def validate_tpl_name(cls, v: str) -> str:
        if not VMNamePattern.match(v):
            raise ValueError("Nom de template invalide")
        return v


class VMTemplateOut(VMTemplateCreate):
    id: int
    is_builtin: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class CloudInitProvisionRequest(BaseModel):
    name: str = Field(min_length=2, max_length=63)
    template_name: str = Field(min_length=2, max_length=64)
    vcpus: int = Field(ge=1, le=64, default=1)
    memory_mb: int = Field(ge=256, le=262144, default=512)
    disk_gb: int = Field(ge=1, le=4096, default=5)
    pool_name: str = Field(default="default", min_length=1, max_length=64)
    network_name: str = Field(default="default", min_length=1, max_length=64)
    description: str = Field(default="", max_length=500)
    autostart: bool = False
    auto_start_now: bool = True
    graphics_type: Literal["vnc", "spice", "both"] = "both"
    keymap: Literal["fr", "en-us"] = "fr"
    ci_username: str = Field(default="alpine", min_length=2, max_length=64)
    ci_password: str = Field(default="", max_length=128)
    ci_ssh_key: str = Field(default="", max_length=2048)
    ci_packages: list[str] = Field(default_factory=list)
    ci_runcmd: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def validate_prov_vm_name(cls, v: str) -> str:
        if not VMNamePattern.match(v):
            raise ValueError("Le nom de VM doit contenir 2-63 caractères (lettres, chiffres, ., _, -)")
        return v

    @field_validator("ci_username")
    @classmethod
    def validate_ci_username(cls, v: str) -> str:
        if not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", v):
            raise ValueError("Nom d'utilisateur Linux invalide (minuscules, chiffres, _, -)")
        return v


class VMResourcesUpdateRequest(BaseModel):
    vcpus: int | None = Field(default=None, ge=1, le=64)
    memory_mb: int | None = Field(default=None, ge=256, le=262144)
    autostart: bool | None = None


class VMDiskAttachRequest(BaseModel):
    pool_name: str = Field(default="default", min_length=1, max_length=64)
    vol_name: str = Field(default="", max_length=128)
    capacity_gb: int = Field(default=10, ge=1, le=4096)
    bus: Literal["virtio", "sata", "scsi"] = "virtio"


class VMCDROMUpdateRequest(BaseModel):
    iso_path: str = Field(default="", max_length=512)


class VMInterfaceAttachRequest(BaseModel):
    network_name: str = Field(default="default", min_length=1, max_length=64)
    model: Literal["virtio", "e1000", "rtl8139"] = "virtio"


class VMCloneRequest(BaseModel):
    new_name: str = Field(min_length=2, max_length=63)
    description: str = Field(default="", max_length=500)
    linked_clone: bool = True

    @field_validator("new_name")
    @classmethod
    def validate_clone_name(cls, v: str) -> str:
        if not VMNamePattern.match(v):
            raise ValueError("Le nom du clone doit contenir 2-63 caractères (lettres, chiffres, ., _, -)")
        return v


class SnapshotScheduleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    vm_name: str = Field(min_length=2, max_length=63)
    interval_minutes: int = Field(ge=5, le=43200, default=360)
    retention_count: int = Field(ge=1, le=100, default=5)
    prefix: str = Field(min_length=2, max_length=32, default="auto")
    enabled: bool = True

    @field_validator("prefix")
    @classmethod
    def validate_prefix(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,31}$", v):
            raise ValueError("Préfixe invalide (alphanumérique, _, - uniquement)")
        return v


class SnapshotScheduleUpdate(BaseModel):
    interval_minutes: int | None = Field(default=None, ge=5, le=43200)
    retention_count: int | None = Field(default=None, ge=1, le=100)
    enabled: bool | None = None


class SnapshotScheduleOut(BaseModel):
    id: int
    name: str
    vm_name: str
    interval_minutes: int
    retention_count: int
    prefix: str
    enabled: bool
    last_run_at: datetime | None
    next_run_at: datetime
    last_status: str
    last_message: str
    created_by: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SensitiveConfirmRequest(BaseModel):
    confirm_name: str = Field(min_length=1, max_length=128)
    delete_storage: bool = False


class SnapshotCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=64)
    description: str = Field(default="", max_length=300)
    quiesce: bool = False

    @field_validator("name")
    @classmethod
    def validate_snap_name(cls, v: str) -> str:
        if not VMNamePattern.match(v):
            raise ValueError("Nom de snapshot invalide")
        return v


class SnapshotOut(BaseModel):
    name: str
    state: str
    created_at: str
    description: str = ""
    is_current: bool = False


# --- Storage Pools & Volumes ---

class StorageVolumeOut(BaseModel):
    name: str
    path: str
    format: str = "qcow2"
    capacity_gb: float
    allocation_gb: float


class StoragePoolOut(BaseModel):
    name: str
    state: str
    autostart: bool
    path: str
    capacity_gb: float
    allocation_gb: float
    available_gb: float
    usage_percent: float
    volumes: list[StorageVolumeOut] = []


class VolumeCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=64)
    capacity_gb: int = Field(ge=1, le=4096)
    format: Literal["qcow2", "raw"] = "qcow2"

    @field_validator("name")
    @classmethod
    def validate_vol_name(cls, v: str) -> str:
        if not VMNamePattern.match(v.replace(".qcow2", "").replace(".img", "")):
            raise ValueError("Nom de volume invalide")
        return v


# --- Virtual Networks ---

class DHCPLeaseOut(BaseModel):
    mac: str
    ip_address: str
    hostname: str = ""
    expiry_time: str = ""


class NetworkOut(BaseModel):
    name: str
    uuid: str
    active: bool
    autostart: bool
    persistent: bool
    bridge: str
    forward_mode: str
    cidr: str = ""
    dhcp_start: str = ""
    dhcp_end: str = ""
    leases: list[DHCPLeaseOut] = []


class NetworkCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=64)
    forward_mode: Literal["nat", "isolated"] = "nat"
    bridge_name: str = Field(default="", max_length=32)
    subnet_ip: str = Field(default="192.168.150.1", max_length=32)
    netmask: str = Field(default="255.255.255.0", max_length=32)
    dhcp_start: str = Field(default="192.168.150.10", max_length=32)
    dhcp_end: str = Field(default="192.168.150.250", max_length=32)
    autostart: bool = True

    @field_validator("name")
    @classmethod
    def validate_net_name(cls, v: str) -> str:
        if not VMNamePattern.match(v):
            raise ValueError("Nom de réseau invalide")
        return v


# --- Telemetry & Alerts ---

class MetricSampleOut(BaseModel):
    timestamp: datetime
    scope: str
    target_name: str
    cpu_percent: float
    memory_used_mb: float
    memory_total_mb: float
    memory_percent: float
    disk_read_kbps: float
    disk_write_kbps: float
    net_rx_kbps: float
    net_tx_kbps: float

    model_config = {"from_attributes": True}


class AlertRuleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    scope: Literal["host", "vm", "pool"] = "vm"
    metric: Literal["cpu_percent", "memory_percent", "pool_percent"] = "cpu_percent"
    threshold: float = Field(ge=1.0, le=100.0)
    severity: Literal["info", "warning", "critical"] = "warning"
    enabled: bool = True


class AlertRuleOut(AlertRuleCreate):
    id: int
    model_config = {"from_attributes": True}


class AlertEventOut(BaseModel):
    id: int
    rule_id: int
    rule_name: str
    target_name: str
    severity: str
    metric: str
    value: float
    threshold: float
    message: str
    acknowledged: bool
    acknowledged_by: str
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Audit ---

class AuditLogOut(BaseModel):
    id: int
    timestamp: datetime
    username: str
    role: str
    action: str
    target_type: str
    target_id: str
    status: str
    details: str
    client_ip: str

    model_config = {"from_attributes": True}


# --- Alert Webhooks ---

def _validate_http_url(url: str) -> str:
    cleaned = url.strip()
    if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
        raise ValueError("L'URL du webhook doit commencer par https:// ou http://")
    return cleaned


class WebhookCreate(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    provider: Literal["discord", "slack", "generic"] = "discord"
    url: str = Field(min_length=10, max_length=512)
    min_severity: Literal["info", "warning", "critical"] = "warning"
    enabled: bool = True

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        return _validate_http_url(v)


class WebhookUpdate(BaseModel):
    provider: Literal["discord", "slack", "generic"] | None = None
    url: str | None = Field(default=None, min_length=10, max_length=512)
    min_severity: Literal["info", "warning", "critical"] | None = None
    enabled: bool | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str | None) -> str | None:
        return _validate_http_url(v) if v is not None else None


class WebhookOut(BaseModel):
    id: int
    name: str
    provider: str
    masked_url: str
    min_severity: str
    enabled: bool
    last_status: str
    last_error: str
    last_sent_at: datetime | None
    created_at: datetime


# --- Network Topology ---

class TopologyHostOut(BaseModel):
    hostname: str
    driver_mode: str
    hypervisor_version: str = ""
    cpu_cores: int = 0
    memory_total_mb: int = 0
    memory_free_mb: int = 0
    cpu_percent: float = 0.0
    memory_percent: float = 0.0
    connected: bool = True
    active_vms: int = 0
    total_vms: int = 0


class TopologyNetworkOut(BaseModel):
    name: str
    uuid: str = ""
    active: bool = True
    autostart: bool = False
    bridge: str = ""
    forward_mode: str = "nat"
    cidr: str = ""
    dhcp_start: str = ""
    dhcp_end: str = ""
    leases: list[DHCPLeaseOut] = []
    vm_count: int = 0
    synthetic: bool = False


class TopologyVMInterfaceOut(BaseModel):
    mac: str
    network: str
    model: str = "virtio"
    ip_address: str | None = None


class TopologyVMOut(BaseModel):
    name: str
    uuid: str
    state: str
    vcpus: int
    memory_mb: int
    autostart: bool = False
    cpu_percent: float = 0.0
    memory_percent: float = 0.0
    net_rx_kbps: float = 0.0
    net_tx_kbps: float = 0.0
    disk_read_kbps: float = 0.0
    disk_write_kbps: float = 0.0
    vnc_port: int | None = None
    spice_port: int | None = None
    interfaces: list[TopologyVMInterfaceOut] = []


class TopologyLinkOut(BaseModel):
    id: str
    source_type: Literal["host", "network"]
    source_id: str
    target_type: Literal["network", "vm"]
    target_id: str
    label: str = ""
    mac: str = ""
    ip_address: str | None = None
    model: str = ""
    active: bool = False
    net_rx_kbps: float = 0.0
    net_tx_kbps: float = 0.0


class TopologyForwardOut(BaseModel):
    id: str = ""
    network: str = ""
    ingress: str = ""
    protocol: str = "tcp"
    host_port: int
    target_ip: str
    guest_port: int


class NetworkTopologyOut(BaseModel):
    host: TopologyHostOut
    networks: list[TopologyNetworkOut]
    vms: list[TopologyVMOut]
    links: list[TopologyLinkOut]
    forwards: list[TopologyForwardOut] = []


# --- QEMU Guest Agent ---

class GuestFilesystemOut(BaseModel):
    name: str
    mountpoint: str
    fs_type: str = ""
    total_gb: float = 0.0
    used_gb: float = 0.0
    usage_percent: float = 0.0


class GuestInterfaceOut(BaseModel):
    name: str
    mac: str = ""
    ip_addresses: list[str] = []


class GuestAgentInfoOut(BaseModel):
    vm_name: str
    vm_state: str
    available: bool
    reason: str = ""
    hostname: str = ""
    os_name: str = ""
    os_pretty_name: str = ""
    kernel_release: str = ""
    kernel_version: str = ""
    uptime_seconds: int | None = None
    memory_total_mb: float | None = None
    memory_available_mb: float | None = None
    memory_used_percent: float | None = None
    filesystems: list[GuestFilesystemOut] = []
    interfaces: list[GuestInterfaceOut] = []
    users: list[str] = []


class GuestExecRequest(BaseModel):
    command: str = Field(min_length=1, max_length=512)
    timeout_seconds: int = Field(default=15, ge=2, le=60)


class GuestExecResultOut(BaseModel):
    vm_name: str
    pid: int
    exited: bool
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
