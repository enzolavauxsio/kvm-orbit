"""SQLAlchemy ORM models for users, audit trail, telemetry, alerts, and VM configs."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="viewer")  # admin | operator | viewer
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # success | denied | error
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    client_ip: Mapped[str] = mapped_column(String(64), nullable=False, default="")


class VMConfigRecord(Base):
    """Persists managed VM configurations, metadata, and last known XML backup."""

    __tablename__ = "vm_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    vm_name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    vcpus: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    memory_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=1024)
    disk_gb: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    network_name: Mapped[str] = mapped_column(String(64), nullable=False, default="default")
    iso_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    xml_backup: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MetricSample(Base):
    """Time-series telemetry sample for host and VMs."""

    __tablename__ = "metric_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # host | vm
    target_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    cpu_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    memory_used_mb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    memory_total_mb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    memory_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    disk_read_kbps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    disk_write_kbps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    net_rx_kbps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    net_tx_kbps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


class AlertRule(Base):
    """Configurable monitoring alert thresholds."""

    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="vm")  # host | vm | pool
    metric: Mapped[str] = mapped_column(String(32), nullable=False)  # cpu_percent | memory_percent | pool_percent
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="warning")  # info | warning | critical
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AlertEvent(Base):
    """Triggered alert instances."""

    __tablename__ = "alert_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    rule_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    rule_name: Mapped[str] = mapped_column(String(128), nullable=False)
    target_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    metric: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged_by: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class VMTemplate(Base):
    """Cloud-init base image templates for instant VM provisioning."""

    __tablename__ = "vm_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    os_family: Mapped[str] = mapped_column(String(32), nullable=False, default="linux")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    base_image_url: Mapped[str] = mapped_column(String(512), nullable=False)
    base_image_volume: Mapped[str] = mapped_column(String(128), nullable=False)
    default_vcpus: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    default_memory_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=512)
    default_disk_gb: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    default_username: Mapped[str] = mapped_column(String(64), nullable=False, default="alpine")
    default_packages: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SnapshotSchedule(Base):
    """Automated periodic snapshot rules with retention count per VM."""

    __tablename__ = "snapshot_schedules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    vm_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=360)
    retention_count: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    prefix: Mapped[str] = mapped_column(String(32), nullable=False, default="auto")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    last_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="admin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WebhookEndpoint(Base):
    """External webhook endpoints (Discord, Slack, generic HTTP) for alert dispatch."""

    __tablename__ = "webhook_endpoints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="discord")  # discord | slack | generic
    url: Mapped[str] = mapped_column(String(512), nullable=False)
    min_severity: Mapped[str] = mapped_column(String(16), nullable=False, default="warning")  # info | warning | critical
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
