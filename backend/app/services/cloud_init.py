"""Cloud-Init NoCloud user-data / meta-data generators and built-in template catalog."""

import json
import re
from sqlalchemy.orm import Session

from ..models import VMTemplate


def seed_default_templates(db: Session) -> None:
    """Seed ready-to-use Cloud-Init VM templates on first boot."""
    if db.query(VMTemplate).count() > 0:
        return
    defaults = [
        VMTemplate(
            name="alpine-3.20-cloud",
            display_name="Alpine Linux 3.20 Cloud (Ultra-rapide)",
            os_family="alpine",
            description="Image officielle Alpine Cloud (164 Mo). Démarre avec Cloud-Init en quelques secondes.",
            base_image_url="https://dl-cdn.alpinelinux.org/alpine/v3.20/releases/cloud/nocloud_alpine-3.20.9-x86_64-bios-cloudinit-r0.qcow2",
            base_image_volume="base-alpine-3.20-cloud.qcow2",
            default_vcpus=1,
            default_memory_mb=512,
            default_disk_gb=4,
            default_username="alpine",
            default_packages="curl,htop,qemu-guest-agent",
            is_builtin=True,
        ),
        VMTemplate(
            name="debian-12-cloud",
            display_name="Debian 12 Bookworm GenericCloud",
            os_family="debian",
            description="Image officielle Debian 12 Cloud avec support qemu-guest-agent et SSH.",
            base_image_url="https://cloud.debian.org/images/cloud/bookworm/latest/debian-12-genericcloud-amd64.qcow2",
            base_image_volume="base-debian-12-cloud.qcow2",
            default_vcpus=2,
            default_memory_mb=1024,
            default_disk_gb=10,
            default_username="debian",
            default_packages="curl,vim,qemu-guest-agent",
            is_builtin=True,
        ),
        VMTemplate(
            name="ubuntu-24.04-cloud",
            display_name="Ubuntu 24.04 LTS Noble Cloud",
            os_family="ubuntu",
            description="Image officielle Ubuntu Server 24.04 LTS Cloud-Init.",
            base_image_url="https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img",
            base_image_volume="base-ubuntu-24.04-cloud.qcow2",
            default_vcpus=2,
            default_memory_mb=2048,
            default_disk_gb=12,
            default_username="ubuntu",
            default_packages="curl,qemu-guest-agent",
            is_builtin=True,
        ),
    ]
    db.add_all(defaults)
    db.commit()


def _yaml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def build_cloud_init_user_data(
    *,
    vm_name: str,
    username: str,
    password: str = "",
    ssh_key: str = "",
    packages: list[str] | None = None,
    runcmd: list[str] | None = None,
    keymap: str = "fr",
    os_family: str = "linux",
) -> str:
    """Generate a valid Cloud-Init #cloud-config YAML payload."""
    lines = [
        "#cloud-config",
        f"hostname: {_yaml_str(vm_name)}",
        "manage_etc_hosts: true",
        "users:",
        "  - default",
        f"  - name: {_yaml_str(username)}",
        "    groups: wheel,sudo",
        "    sudo: \"ALL=(ALL) NOPASSWD:ALL\"",
        f"    shell: {'/bin/sh' if os_family == 'alpine' else '/bin/bash'}",
    ]

    if password:
        lines.append("    lock_passwd: false")
        lines.append(f"    plain_text_passwd: {_yaml_str(password)}")
    else:
        lines.append("    lock_passwd: true")

    clean_key = ssh_key.strip()
    if clean_key:
        lines.append("    ssh_authorized_keys:")
        lines.append(f"      - {_yaml_str(clean_key)}")

    if password:
        lines.append("ssh_pwauth: true")
        lines.append("chpasswd:")
        lines.append("  expire: false")

    if keymap == "fr":
        lines.append("keyboard:")
        lines.append("  layout: fr")

    clean_pkgs = [p.strip() for p in (packages or []) if p.strip() and re.match(r"^[a-zA-Z0-9._+-]+$", p.strip())]
    if clean_pkgs:
        lines.append("package_update: true")
        lines.append("packages:")
        for pkg in clean_pkgs:
            lines.append(f"  - {_yaml_str(pkg)}")

    commands = list(runcmd or [])
    if keymap == "fr" and os_family == "alpine":
        commands.insert(0, "setup-keymap fr fr-azerty || true")
    if "qemu-guest-agent" in clean_pkgs:
        qga_cmd = (
            "rc-update add qemu-guest-agent default && rc-service qemu-guest-agent start || true"
            if os_family == "alpine"
            else "systemctl enable --now qemu-guest-agent || true"
        )
        if qga_cmd not in commands:
            commands.append(qga_cmd)
    if commands:
        lines.append("runcmd:")
        for cmd in commands:
            if cmd.strip():
                lines.append(f"  - {_yaml_str(cmd.strip())}")

    return "\n".join(lines) + "\n"


def build_cloud_init_meta_data(vm_name: str, instance_suffix: str) -> str:
    """Generate NoCloud meta-data YAML."""
    return (
        f"instance-id: iid-{vm_name}-{instance_suffix}\n"
        f"local-hostname: {vm_name}\n"
    )
