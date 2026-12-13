"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "KVM Orbit — Plateforme d'administration KVM"
    app_version: str = "1.0.0"

    # Driver configuration
    kvm_driver: Literal["ssh", "libvirt", "mock"] = "ssh"
    kvm_ssh_host: str = "127.0.0.1"
    kvm_ssh_port: int = 22
    kvm_ssh_user: str = "root"
    kvm_ssh_key_path: str = ""
    kvm_ssh_password: str = ""
    kvm_libvirt_uri: str = "qemu:///system"
    kvm_default_image_dir: str = "/var/lib/libvirt/images"

    # Security
    jwt_secret_key: str = "dev-secret-key-change-before-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    # Database & Telemetry
    database_url: str = f"sqlite:///{(ROOT_DIR / 'backend' / 'kvm_manager.db').as_posix()}"
    telemetry_interval_seconds: int = 5
    telemetry_retention_samples: int = 720
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
