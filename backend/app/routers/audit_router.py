"""Audit log query routes, CSV/JSON export, and persisted VM configuration history."""

import csv
import io
import json
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..auth import require_role
from ..database import get_db
from ..models import AuditLog, User, VMConfigRecord
from ..schemas import AuditLogOut

router = APIRouter(prefix="/api/v1/audit", tags=["Journalisation & Configurations"])


def _query_audit_logs(
    db: Session,
    *,
    action: str | None,
    status_filter: str | None,
    username: str | None,
    limit: int,
) -> list[AuditLog]:
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action.contains(action))
    if status_filter:
        q = q.filter(AuditLog.status == status_filter)
    if username:
        q = q.filter(AuditLog.username == username)
    return q.order_by(AuditLog.timestamp.desc()).limit(limit).all()


@router.get("/logs", response_model=list[AuditLogOut])
def list_audit_logs(
    action: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    username: str | None = Query(default=None),
    limit: int = Query(default=150, ge=1, le=500),
    _: User = Depends(require_role("viewer")),
    db: Session = Depends(get_db),
):
    return _query_audit_logs(
        db,
        action=action,
        status_filter=status_filter,
        username=username,
        limit=limit,
    )


@router.get("/export")
def export_audit_logs(
    request: Request,
    export_format: Literal["csv", "json"] = Query(default="csv", alias="format"),
    action: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    username: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
    user: User = Depends(require_role("viewer")),
    db: Session = Depends(get_db),
):
    rows = _query_audit_logs(
        db,
        action=action,
        status_filter=status_filter,
        username=username,
        limit=limit,
    )
    client_ip = request.client.host if request.client else ""
    record_audit(
        db=db,
        username=user.username,
        role=user.role,
        action="AUDIT_EXPORT",
        target_type="audit",
        target_id=export_format,
        status="success",
        details=f"{len(rows)} entrées exportées",
        client_ip=client_ip,
    )

    if export_format == "json":
        payload = [
            {
                "id": r.id,
                "timestamp": r.timestamp.isoformat() if r.timestamp else "",
                "username": r.username,
                "role": r.role,
                "action": r.action,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "status": r.status,
                "details": r.details,
                "client_ip": r.client_ip,
            }
            for r in rows
        ]
        return Response(
            content=json.dumps(payload, indent=2, ensure_ascii=False),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="kvm-orbit-audit.json"'},
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "timestamp", "username", "role", "action", "target_type", "target_id", "status", "details", "client_ip"])
    for r in rows:
        writer.writerow([
            r.id,
            r.timestamp.isoformat() if r.timestamp else "",
            r.username,
            r.role,
            r.action,
            r.target_type,
            r.target_id,
            r.status,
            r.details,
            r.client_ip,
        ])
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="kvm-orbit-audit.csv"'},
    )


@router.get("/configs")
def list_saved_vm_configs(_: User = Depends(require_role("viewer")), db: Session = Depends(get_db)):
    records = db.query(VMConfigRecord).order_by(VMConfigRecord.updated_at.desc()).all()
    return [
        {
            "vm_name": r.vm_name,
            "description": r.description,
            "vcpus": r.vcpus,
            "memory_mb": r.memory_mb,
            "disk_gb": r.disk_gb,
            "network_name": r.network_name,
            "iso_path": r.iso_path,
            "created_by": r.created_by,
            "updated_at": r.updated_at,
            "has_xml_backup": bool(r.xml_backup),
        }
        for r in records
    ]
