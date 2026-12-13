"""Background scheduler creating periodic VM snapshots with automatic retention pruning."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..database import get_session_factory
from ..drivers.base import HypervisorDriver
from ..models import SnapshotSchedule

logger = logging.getLogger("kvm_orbit.scheduler")


def execute_snapshot_schedule(
    db: Session,
    driver: HypervisorDriver,
    schedule: SnapshotSchedule,
    *,
    actor_username: str = "scheduler",
    actor_role: str = "system",
    client_ip: str = "",
) -> dict:
    """Create a scheduled snapshot for schedule.vm_name and prune oldest ones beyond retention_count."""
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%d-%H%M%S")
    snap_name = f"{schedule.prefix}-{stamp}"

    existing = driver.list_snapshots(schedule.vm_name)
    existing_names = {s["name"] for s in existing}
    suffix = 1
    while snap_name in existing_names:
        snap_name = f"{schedule.prefix}-{stamp}-{suffix}"
        suffix += 1

    try:
        created = driver.create_snapshot(
            schedule.vm_name,
            snap_name,
            description=f"Sauvegarde planifiée ({schedule.name})",
        )
        all_snaps = driver.list_snapshots(schedule.vm_name)
        prefix_filter = f"{schedule.prefix}-"
        managed = sorted(
            [s for s in all_snaps if s["name"].startswith(prefix_filter)],
            key=lambda s: (s.get("created_at") or "", s["name"]),
        )
        pruned: list[str] = []
        excess = len(managed) - schedule.retention_count
        if excess > 0:
            for old in managed[:excess]:
                driver.delete_snapshot(schedule.vm_name, old["name"])
                pruned.append(old["name"])

        schedule.last_run_at = now
        schedule.next_run_at = now + timedelta(minutes=schedule.interval_minutes)
        schedule.last_status = "success"
        kept = len(managed) - len(pruned)
        schedule.last_message = (
            f"Snapshot '{snap_name}' créé ({kept} conservé(s), {len(pruned)} purgé(s))."
        )
        db.commit()
        db.refresh(schedule)

        record_audit(
            db=db,
            username=actor_username,
            role=actor_role,
            action="SNAPSHOT_SCHEDULE_RUN",
            target_type="snapshot",
            target_id=f"{schedule.vm_name}/{snap_name}",
            status="success",
            details=schedule.last_message,
            client_ip=client_ip,
        )
        return {"schedule": schedule, "snapshot": created, "pruned": pruned}
    except Exception as exc:
        schedule.last_run_at = now
        schedule.next_run_at = now + timedelta(minutes=schedule.interval_minutes)
        schedule.last_status = "error"
        schedule.last_message = str(exc)
        db.commit()
        db.refresh(schedule)

        record_audit(
            db=db,
            username=actor_username,
            role=actor_role,
            action="SNAPSHOT_SCHEDULE_RUN",
            target_type="snapshot",
            target_id=f"{schedule.vm_name}/{snap_name}",
            status="error",
            details=str(exc),
            client_ip=client_ip,
        )
        raise


class SnapshotSchedulerService:
    """Periodic asyncio worker running due snapshot schedules."""

    def __init__(self, driver: HypervisorDriver, poll_seconds: int = 30) -> None:
        self.driver = driver
        self.poll_seconds = poll_seconds
        self._task: asyncio.Task | None = None
        self._running = False

    def run_due_once(self) -> int:
        now = datetime.now(timezone.utc)
        SessionLocal = get_session_factory()
        db = SessionLocal()
        executed = 0
        try:
            due = (
                db.query(SnapshotSchedule)
                .filter(SnapshotSchedule.enabled.is_(True), SnapshotSchedule.next_run_at <= now)
                .all()
            )
            for sched in due:
                try:
                    execute_snapshot_schedule(db, self.driver, sched)
                    executed += 1
                except Exception as exc:
                    logger.warning("Échec snapshot planifié '%s': %s", sched.name, exc)
        finally:
            db.close()
        return executed

    async def _loop(self) -> None:
        while self._running:
            try:
                await asyncio.to_thread(self.run_due_once)
            except Exception as exc:
                logger.warning("Erreur boucle planificateur snapshots: %s", exc)
            await asyncio.sleep(self.poll_seconds)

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
