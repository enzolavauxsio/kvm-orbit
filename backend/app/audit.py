"""Audit logging service persisting all actions and writing structured app logs."""

import logging
from sqlalchemy.orm import Session

from .models import AuditLog

logger = logging.getLogger("kvm_orbit.audit")


def record_audit(
    db: Session,
    *,
    username: str,
    role: str,
    action: str,
    target_type: str,
    target_id: str = "",
    status: str = "success",
    details: str = "",
    client_ip: str = "",
) -> AuditLog:
    """Persist an audit entry in SQLite and emit a structured log line."""
    entry = AuditLog(
        username=username,
        role=role,
        action=action,
        target_type=target_type,
        target_id=target_id,
        status=status,
        details=details,
        client_ip=client_ip,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    logger.info(
        "AUDIT user=%s role=%s action=%s target=%s:%s status=%s ip=%s details=%s",
        username,
        role,
        action,
        target_type,
        target_id,
        status,
        client_ip,
        details,
    )
    return entry
