import ipaddress
import re
from typing import Literal
from pydantic import BaseModel, Field, model_validator, field_validator

NAME = r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}$"
IFACE = r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,14}$"
MAC = r"^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$"


class Reservation(BaseModel):
    mac: str
    ip: str
    hostname: str = Field(default="", max_length=63)

    @field_validator("mac")
    @classmethod
    def validate_mac(cls, value):
        value = value.lower()
        if not re.fullmatch(MAC, value) or int(value[:2], 16) & 1:
            raise ValueError("A unicast MAC address is required.")
        return value

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, value):
        return str(ipaddress.IPv4Address(value))

    @field_validator("hostname")
    @classmethod
    def validate_hostname(cls, value):
        if value and not re.fullmatch(NAME, value):
            raise ValueError("Invalid hostname.")
        return value


class NetworkSpec(BaseModel):
    name: str = Field(pattern=NAME)
    mode: Literal["nat", "isolated", "route", "bridge", "direct"] = "nat"
    bridge: str = Field(default="", max_length=15)
    uplink: str = Field(default="", max_length=15)
    direct_mode: Literal["bridge", "private", "vepa", "passthrough"] = "bridge"
    cidr: str = "10.40.0.1/24"
    dhcp: bool = True
    dhcp_start: str = "10.40.0.100"
    dhcp_end: str = "10.40.0.200"
    reservations: list[Reservation] = Field(default_factory=list, max_length=512)
    dns_forwarders: list[str] = Field(default_factory=list, max_length=4)
    autostart: bool = True

    @model_validator(mode="after")
    def validate_network(self):
        for value in (self.bridge, self.uplink):
            if value and not re.fullmatch(IFACE, value):
                raise ValueError("Invalid host interface name.")
        if self.mode == "bridge":
            if not self.bridge:
                raise ValueError("Select an existing host bridge.")
        if self.mode == "direct" and not self.uplink:
            raise ValueError("Select a host uplink.")
        if self.mode in ("bridge", "direct"):
            if self.reservations:
                raise ValueError("DHCP reservations belong to the external DHCP server on this network.")
            return self
        address = ipaddress.IPv4Interface(self.cidr)
        subnet = address.network
        if subnet.prefixlen > 29 or address.ip in (subnet.network_address, subnet.broadcast_address):
            raise ValueError("Choose a valid gateway and a subnet with room for guests.")
        self.cidr = str(address)
        if self.dhcp:
            start, end = ipaddress.IPv4Address(self.dhcp_start), ipaddress.IPv4Address(self.dhcp_end)
            if start > end or any(ip not in subnet or ip in (subnet.network_address, subnet.broadcast_address) for ip in (start, end)):
                raise ValueError("The DHCP range must be ordered and inside the subnet.")
            if start <= address.ip <= end:
                raise ValueError("The DHCP range contains the gateway.")
        elif self.reservations:
            raise ValueError("Enable DHCP to use reservations.")
        seen_macs, seen_ips = set(), set()
        for reservation in self.reservations:
            ip = ipaddress.IPv4Address(reservation.ip)
            if ip not in subnet or ip in (address.ip, subnet.network_address, subnet.broadcast_address):
                raise ValueError("Reservation address is outside the usable subnet.")
            if reservation.mac in seen_macs or reservation.ip in seen_ips:
                raise ValueError("Duplicate reservation MAC or IP.")
            seen_macs.add(reservation.mac)
            seen_ips.add(reservation.ip)
        self.dns_forwarders = [str(ipaddress.ip_address(x)) for x in self.dns_forwarders]
        return self


class AddressSpec(BaseModel):
    mode: Literal["dhcp", "reservation", "static"] = "dhcp"
    addresses: list[str] = Field(default_factory=list, max_length=8)
    gateway: str = ""
    dns: list[str] = Field(default_factory=list, max_length=4)
    default_route: bool = True
    metric: int = Field(default=100, ge=1, le=65535)

    @model_validator(mode="after")
    def validate_address(self):
        self.addresses = [str(ipaddress.ip_interface(x)) for x in self.addresses]
        self.dns = [str(ipaddress.ip_address(x)) for x in self.dns]
        if self.gateway:
            gateway = ipaddress.ip_address(self.gateway)
            if self.mode != "static" or not self.default_route:
                raise ValueError("A gateway requires static addressing and a default route.")
            if not any(gateway in ipaddress.ip_interface(x).network for x in self.addresses):
                raise ValueError("The gateway must be reachable in one of the configured subnets.")
        if self.mode in ("static", "reservation") and not self.addresses:
            raise ValueError("An address and prefix are required.")
        if self.mode == "reservation" and (len(self.addresses) != 1 or ipaddress.ip_interface(self.addresses[0]).version != 4):
            raise ValueError("A DHCP reservation requires one IPv4 address.")
        if self.mode == "dhcp" and self.addresses:
            raise ValueError("Use static addressing or a reservation to choose an address.")
        return self


class NICSpec(BaseModel):
    network: str = Field(pattern=NAME)
    model: Literal["virtio", "e1000", "rtl8139"] = "virtio"
    mac: str = ""
    address: AddressSpec = Field(default_factory=AddressSpec)

    @field_validator("mac")
    @classmethod
    def validate_mac(cls, value):
        if not value:
            return value
        return Reservation(mac=value, ip="10.0.0.1").mac


class DiskSpec(BaseModel):
    pool: str = Field(min_length=1, max_length=64)
    volume: str = Field(default="", max_length=128)
    capacity_gb: int = Field(default=10, ge=1, le=4096)
    bus: Literal["virtio", "scsi", "sata"] = "virtio"


class DiskGrow(BaseModel):
    capacity_gb: int = Field(ge=1, le=4096)


class HostBridgeSpec(BaseModel):
    bridge: str = Field(pattern=r"^ko[a-zA-Z0-9_-]{1,12}$")
    uplink: str = Field(default="", max_length=15)
    vlan: int | None = Field(default=None, ge=1, le=4094)

    @model_validator(mode="after")
    def validate_bridge(self):
        if self.uplink and not re.fullmatch(IFACE, self.uplink):
            raise ValueError("Invalid uplink interface.")
        if self.vlan and not self.uplink:
            raise ValueError("A VLAN needs a parent uplink.")
        if self.uplink.startswith(("tailscale", "virbr", "vnet", "lo", "ko")):
            raise ValueError("Select a physical uplink.")
        return self


class ForwardSpec(BaseModel):
    network: str = Field(pattern=NAME)
    ingress: str = Field(pattern=IFACE)
    protocol: Literal["tcp", "udp"] = "tcp"
    host_port: int = Field(ge=1, le=65535)
    target_ip: str
    guest_port: int = Field(ge=1, le=65535)

    @field_validator("target_ip")
    @classmethod
    def validate_target(cls, value):
        return str(ipaddress.IPv4Address(value))


class CheckpointAction(BaseModel):
    checkpoint: str = Field(pattern=r"^/org/freedesktop/NetworkManager/Checkpoint/[0-9]+$")


from ..schemas import CloudInitProvisionRequest


class ProvisionSpec(BaseModel):
    deployment: CloudInitProvisionRequest
    interfaces: list[NICSpec] = Field(min_length=1, max_length=16)
    disks: list[DiskSpec] = Field(default_factory=list, max_length=16)
