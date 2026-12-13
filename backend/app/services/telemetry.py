"""Real-time telemetry collector, rate calculator, alert engine, and WebSocket hub."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
import time
from typing import Any

from fastapi import WebSocket
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_session_factory
from ..drivers.base import HypervisorDriver, RawHostCounters
from ..models import AlertEvent, AlertRule, MetricSample
from .webhook_service import dispatch_alert_webhooks

logger = logging.getLogger("kvm_orbit.telemetry")


def seed_default_alert_rules(db: Session) -> None:
    """Create sensible default alert thresholds if none exist."""
    if db.query(AlertRule).count() > 0:
        return
    defaults = [
        AlertRule(name="CPU VM élevé (> 85%)", scope="vm", metric="cpu_percent", threshold=85.0, severity="warning", enabled=True),
        AlertRule(name="CPU Hôte critique (> 90%)", scope="host", metric="cpu_percent", threshold=90.0, severity="critical", enabled=True),
        AlertRule(name="Mémoire Hôte élevée (> 85%)", scope="host", metric="memory_percent", threshold=85.0, severity="warning", enabled=True),
        AlertRule(name="Pool stockage saturé (> 85%)", scope="pool", metric="pool_percent", threshold=85.0, severity="critical", enabled=True),
    ]
    db.add_all(defaults)
    db.commit()


class TelemetryService:
    """Collects host/VM counters periodically, computes rates, evaluates alerts, and broadcasts updates."""

    def __init__(self, driver: HypervisorDriver) -> None:
        self.driver = driver
        self._prev_time: float | None = None
        self._prev_host: RawHostCounters | None = None
        self._prev_vms: dict[str, Any] = {}
        self._latest_snapshot: dict[str, Any] = {"host": None, "vms": {}, "alerts": []}
        self._clients: set[WebSocket] = set()
        self._task: asyncio.Task | None = None
        self._running = False

    def get_latest_map(self) -> dict[str, Any]:
        return self._latest_snapshot

    async def register_ws(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)
        if self._latest_snapshot["host"] is not None:
            await ws.send_json({"type": "telemetry", "data": self._latest_snapshot})

    def unregister_ws(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    def collect_once(self) -> dict[str, Any]:
        """Synchronously collect one sample, compute rates, persist metrics, and evaluate alerts."""
        raw = self.driver.collect_raw_stats()
        now_mono = time.monotonic()
        now_utc = datetime.now(timezone.utc)
        dt = (now_mono - self._prev_time) if self._prev_time is not None else 0.0

        # Host CPU %
        host_cpu_pct = 0.0
        if self._prev_host is not None and dt > 0:
            delta_total = raw.cpu_total_ticks - self._prev_host.cpu_total_ticks
            delta_busy = raw.cpu_busy_ticks - self._prev_host.cpu_busy_ticks
            if delta_total > 0 and delta_busy >= 0:
                host_cpu_pct = round(min(100.0, (delta_busy / delta_total) * 100.0), 2)

        host_mem_pct = (
            round(min(100.0, (raw.memory_used_mb / raw.memory_total_mb) * 100.0), 2)
            if raw.memory_total_mb > 0
            else 0.0
        )

        host_sample = {
            "timestamp": now_utc.isoformat(),
            "scope": "host",
            "target_name": raw.hostname,
            "cpu_percent": host_cpu_pct,
            "memory_used_mb": round(raw.memory_used_mb, 2),
            "memory_total_mb": round(raw.memory_total_mb, 2),
            "memory_percent": host_mem_pct,
            "disk_read_kbps": 0.0,
            "disk_write_kbps": 0.0,
            "net_rx_kbps": 0.0,
            "net_tx_kbps": 0.0,
        }

        vm_samples: dict[str, dict[str, Any]] = {}
        new_prev_vms: dict[str, Any] = {}

        for vm in raw.vms:
            cpu_pct = 0.0
            rd_kbps = 0.0
            wr_kbps = 0.0
            rx_kbps = 0.0
            tx_kbps = 0.0

            prev = self._prev_vms.get(vm.name)
            if prev is not None and dt > 0 and vm.state == "running":
                d_cpu_ns = vm.cpu_time_ns - prev.cpu_time_ns
                if d_cpu_ns >= 0:
                    cpu_pct = round(min(100.0, (d_cpu_ns / (dt * 1e9 * max(1, vm.vcpus))) * 100.0), 2)
                rd_kbps = round(max(0.0, (vm.disk_read_bytes - prev.disk_read_bytes) / 1024.0 / dt), 2)
                wr_kbps = round(max(0.0, (vm.disk_write_bytes - prev.disk_write_bytes) / 1024.0 / dt), 2)
                rx_kbps = round(max(0.0, (vm.net_rx_bytes - prev.net_rx_bytes) / 1024.0 / dt), 2)
                tx_kbps = round(max(0.0, (vm.net_tx_bytes - prev.net_tx_bytes) / 1024.0 / dt), 2)

            mem_pct = (
                round(min(100.0, (vm.memory_used_mb / vm.memory_total_mb) * 100.0), 2)
                if vm.memory_total_mb > 0 and vm.state == "running"
                else 0.0
            )
            vm_samples[vm.name] = {
                "timestamp": now_utc.isoformat(),
                "scope": "vm",
                "target_name": vm.name,
                "state": vm.state,
                "cpu_percent": cpu_pct,
                "memory_used_mb": round(vm.memory_used_mb, 2),
                "memory_total_mb": round(vm.memory_total_mb, 2),
                "memory_percent": mem_pct,
                "disk_read_kbps": rd_kbps,
                "disk_write_kbps": wr_kbps,
                "net_rx_kbps": rx_kbps,
                "net_tx_kbps": tx_kbps,
            }
            new_prev_vms[vm.name] = vm

        self._prev_time = now_mono
        self._prev_host = raw
        self._prev_vms = new_prev_vms

        # Persist samples and evaluate alert rules
        SessionLocal = get_session_factory()
        db = SessionLocal()
        triggered_alerts: list[dict[str, Any]] = []
        try:
            db.add(
                MetricSample(
                    timestamp=now_utc,
                    scope="host",
                    target_name=raw.hostname,
                    cpu_percent=host_sample["cpu_percent"],
                    memory_used_mb=host_sample["memory_used_mb"],
                    memory_total_mb=host_sample["memory_total_mb"],
                    memory_percent=host_sample["memory_percent"],
                    disk_read_kbps=0.0,
                    disk_write_kbps=0.0,
                    net_rx_kbps=0.0,
                    net_tx_kbps=0.0,
                )
            )
            for vname, vs in vm_samples.items():
                db.add(
                    MetricSample(
                        timestamp=now_utc,
                        scope="vm",
                        target_name=vname,
                        cpu_percent=vs["cpu_percent"],
                        memory_used_mb=vs["memory_used_mb"],
                        memory_total_mb=vs["memory_total_mb"],
                        memory_percent=vs["memory_percent"],
                        disk_read_kbps=vs["disk_read_kbps"],
                        disk_write_kbps=vs["disk_write_kbps"],
                        net_rx_kbps=vs["net_rx_kbps"],
                        net_tx_kbps=vs["net_tx_kbps"],
                    )
                )

            triggered_alerts = self._evaluate_alerts(db, host_sample, vm_samples, now_utc)
            if triggered_alerts:
                dispatch_alert_webhooks(db, triggered_alerts)
            self._prune_old_samples(db)
            db.commit()
        finally:
            db.close()

        self._latest_snapshot = {
            "host": host_sample,
            "vms": vm_samples,
            "alerts": triggered_alerts,
        }
        return self._latest_snapshot

    def _evaluate_alerts(
        self,
        db: Session,
        host_sample: dict[str, Any],
        vm_samples: dict[str, dict[str, Any]],
        now_utc: datetime,
    ) -> list[dict[str, Any]]:
        rules = db.query(AlertRule).filter(AlertRule.enabled.is_(True)).all()
        pools = []
        if any(r.scope == "pool" for r in rules):
            try:
                pools = self.driver.list_storage_pools()
            except Exception:
                pools = []

        cooldown_cutoff = now_utc - timedelta(minutes=2)
        new_events: list[dict[str, Any]] = []

        for rule in rules:
            targets: list[tuple[str, float]] = []
            if rule.scope == "host":
                targets.append((host_sample["target_name"], float(host_sample.get(rule.metric, 0.0))))
            elif rule.scope == "vm":
                for vname, vs in vm_samples.items():
                    if vs.get("state") == "running":
                        targets.append((vname, float(vs.get(rule.metric, 0.0))))
            elif rule.scope == "pool":
                for p in pools:
                    targets.append((p["name"], float(p.get("usage_percent", 0.0))))

            for target_name, val in targets:
                if val < rule.threshold:
                    continue
                recent = (
                    db.query(AlertEvent)
                    .filter(
                        AlertEvent.rule_id == rule.id,
                        AlertEvent.target_name == target_name,
                        AlertEvent.created_at >= cooldown_cutoff,
                    )
                    .first()
                )
                if recent is not None:
                    continue
                msg = f"[{rule.severity.upper()}] {rule.name} sur '{target_name}': {val:.1f}% >= {rule.threshold:.1f}%"
                evt = AlertEvent(
                    rule_id=rule.id,
                    rule_name=rule.name,
                    target_name=target_name,
                    severity=rule.severity,
                    metric=rule.metric,
                    value=round(val, 2),
                    threshold=rule.threshold,
                    message=msg,
                )
                db.add(evt)
                new_events.append(
                    {
                        "rule_name": rule.name,
                        "target_name": target_name,
                        "severity": rule.severity,
                        "value": round(val, 2),
                        "threshold": rule.threshold,
                        "message": msg,
                    }
                )
        return new_events

    def _prune_old_samples(self, db: Session) -> None:
        settings = get_settings()
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.telemetry_interval_seconds * settings.telemetry_retention_samples)
        db.query(MetricSample).filter(MetricSample.timestamp < cutoff).delete()

    async def _loop(self) -> None:
        interval = max(2, get_settings().telemetry_interval_seconds)
        while self._running:
            try:
                snapshot = await asyncio.to_thread(self.collect_once)
                await self._broadcast({"type": "telemetry", "data": snapshot})
            except Exception as exc:
                logger.warning("Erreur lors de la collecte télémétrique: %s", exc)
            await asyncio.sleep(interval)

    async def _broadcast(self, message: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._clients.discard(ws)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._running = True
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
