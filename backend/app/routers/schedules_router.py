"""Scheduled snapshot and retention management routes."""

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..auth import require_role
from ..database import get_db
from ..drivers.factory import get_driver
from ..models import SnapshotSchedule, User
from ..schemas import SnapshotScheduleCreate, SnapshotScheduleOut, SnapshotScheduleUpdate
from ..services.snapshot_scheduler import execute_snapshot_schedule

router = APIRouter(prefix="/api/v1/schedules/snapshots", tags=["Sauvegardes Planifiées"])


@router.get("", response_model=list[SnapshotScheduleOut])
def list_snapshot_schedules(
    vm_name: str | None = Query(default=None),
    _: User = Depends(require_role("viewer")),
    db: Session = Depends(get_db),
):
    q = db.query(SnapshotSchedule)
    if vm_name:
        q = q.filter(SnapshotSchedule.vm_name == vm_name)
    return q.order_by(SnapshotSchedule.id.desc()).all()


@router.post("", response_model=SnapshotScheduleOut, status_code=status.HTTP_201_CREATED)
def create_snapshot_schedule(
    payload: SnapshotScheduleCreate,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    if db.query(SnapshotSchedule).filter(SnapshotSchedule.name == payload.name).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Une planification avec ce nom existe déjà")

    # Verify target VM exists
    get_driver().get_vm(payload.vm_name)

    now = datetime.now(timezone.utc)
    sched = SnapshotSchedule(
        name=payload.name,
        vm_name=payload.vm_name,
        interval_minutes=payload.interval_minutes,
        retention_count=payload.retention_count,
        prefix=payload.prefix,
        enabled=payload.enabled,
        next_run_at=now + timedelta(minutes=payload.interval_minutes),
        created_by=user.username,
    )
    db.add(sched)
    db.commit()
    db.refresh(sched)
    record_audit(
        db=db,
        username=user.username,
        role=user.role,
        action="SNAPSHOT_SCHEDULE_CREATE",
        target_type="snapshot_schedule",
        target_id=f"{sched.vm_name}/{sched.name}",
        status="success",
        details=f"interval={sched.interval_minutes}m, retention={sched.retention_count}, prefix={sched.prefix}",
        client_ip=client_ip,
    )
    return sched


@router.patch("/{schedule_id}", response_model=SnapshotScheduleOut)
def update_snapshot_schedule(
    schedule_id: int,
    payload: SnapshotScheduleUpdate,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    sched = db.query(SnapshotSchedule).filter(SnapshotSchedule.id == schedule_id).first()
    if not sched:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Planification introuvable")

    if payload.interval_minutes is not None:
        sched.interval_minutes = payload.interval_minutes
    if payload.retention_count is not None:
        sched.retention_count = payload.retention_count
    if payload.enabled is not None:
        sched.enabled = payload.enabled
    db.commit()
    db.refresh(sched)
    record_audit(
        db=db,
        username=user.username,
        role=user.role,
        action="SNAPSHOT_SCHEDULE_UPDATE",
        target_type="snapshot_schedule",
        target_id=sched.name,
        status="success",
        details=f"enabled={sched.enabled}, interval={sched.interval_minutes}m, retention={sched.retention_count}",
        client_ip=client_ip,
    )
    return sched


@router.post("/{schedule_id}/run")
def run_snapshot_schedule_now(
    schedule_id: int,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    sched = db.query(SnapshotSchedule).filter(SnapshotSchedule.id == schedule_id).first()
    if not sched:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Planification introuvable")

    result = execute_snapshot_schedule(
        db,
        get_driver(),
        sched,
        actor_username=user.username,
        actor_role=user.role,
        client_ip=client_ip,
    )
    return {
        "schedule": SnapshotScheduleOut.model_validate(result["schedule"]),
        "snapshot": result["snapshot"],
        "pruned": result["pruned"],
    }


@router.delete("/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_snapshot_schedule(
    schedule_id: int,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    sched = db.query(SnapshotSchedule).filter(SnapshotSchedule.id == schedule_id).first()
    if not sched:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Planification introuvable")
    name = sched.name
    db.delete(sched)
    db.commit()
    record_audit(
        db=db,
        username=user.username,
        role=user.role,
        action="SNAPSHOT_SCHEDULE_DELETE",
        target_type="snapshot_schedule",
        target_id=name,
        status="success",
        client_ip=client_ip,
    )
