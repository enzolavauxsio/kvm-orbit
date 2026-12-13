"""Real-time telemetry, historical metrics, alerting rules, and WebSocket stream."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..auth import decode_token, require_role
from ..database import get_db
from ..models import AlertEvent, AlertRule, MetricSample, User, WebhookEndpoint
from ..schemas import (
    AlertEventOut,
    AlertRuleCreate,
    AlertRuleOut,
    MetricSampleOut,
    WebhookCreate,
    WebhookOut,
    WebhookUpdate,
)
from ..services.webhook_service import post_webhook_event, serialize_webhook

router = APIRouter(tags=["Supervision & Alertes"])


@router.get("/api/v1/monitoring/latest")
def get_latest_telemetry(request: Request, _: User = Depends(require_role("viewer"))):
    telemetry = request.app.state.telemetry
    snap = telemetry.get_latest_map()
    if snap["host"] is None:
        snap = telemetry.collect_once()
    return snap


@router.get("/api/v1/monitoring/history", response_model=list[MetricSampleOut])
def get_metric_history(
    scope: str = Query(default="host"),
    target_name: str | None = Query(default=None),
    limit: int = Query(default=60, ge=1, le=500),
    _: User = Depends(require_role("viewer")),
    db: Session = Depends(get_db),
):
    q = db.query(MetricSample).filter(MetricSample.scope == scope)
    if target_name:
        q = q.filter(MetricSample.target_name == target_name)
    rows = q.order_by(MetricSample.timestamp.desc()).limit(limit).all()
    return list(reversed(rows))


@router.post("/api/v1/monitoring/collect-now")
def trigger_collect_now(request: Request, _: User = Depends(require_role("operator"))):
    return request.app.state.telemetry.collect_once()


@router.get("/api/v1/alerts/rules", response_model=list[AlertRuleOut])
def list_alert_rules(_: User = Depends(require_role("viewer")), db: Session = Depends(get_db)):
    return db.query(AlertRule).order_by(AlertRule.id.asc()).all()


@router.post("/api/v1/alerts/rules", response_model=AlertRuleOut, status_code=status.HTTP_201_CREATED)
def create_alert_rule(
    payload: AlertRuleCreate,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    if db.query(AlertRule).filter(AlertRule.name == payload.name).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Une règle avec ce nom existe déjà")
    rule = AlertRule(**payload.model_dump())
    db.add(rule)
    db.commit()
    db.refresh(rule)
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="ALERT_RULE_CREATE",
        target_type="alert_rule",
        target_id=rule.name,
        status="success",
        details=f"{rule.scope}.{rule.metric} >= {rule.threshold}",
        client_ip=client_ip,
    )
    return rule


@router.delete("/api/v1/alerts/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_alert_rule(
    rule_id: int,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    rule = db.query(AlertRule).filter(AlertRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Règle introuvable")
    name = rule.name
    db.delete(rule)
    db.commit()
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="ALERT_RULE_DELETE",
        target_type="alert_rule",
        target_id=name,
        status="success",
        client_ip=client_ip,
    )


@router.get("/api/v1/alerts/events", response_model=list[AlertEventOut])
def list_alert_events(
    limit: int = Query(default=100, ge=1, le=500),
    unacknowledged_only: bool = Query(default=False),
    _: User = Depends(require_role("viewer")),
    db: Session = Depends(get_db),
):
    q = db.query(AlertEvent)
    if unacknowledged_only:
        q = q.filter(AlertEvent.acknowledged.is_(False))
    return q.order_by(AlertEvent.created_at.desc()).limit(limit).all()


@router.post("/api/v1/alerts/events/{event_id}/acknowledge", response_model=AlertEventOut)
def acknowledge_alert(
    event_id: int,
    request: Request,
    user: User = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    evt = db.query(AlertEvent).filter(AlertEvent.id == event_id).first()
    if not evt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alerte introuvable")
    evt.acknowledged = True
    evt.acknowledged_by = user.username
    db.commit()
    db.refresh(evt)
    record_audit(
        db=db,
        username=user.username,
        role=user.role,
        action="ALERT_ACK",
        target_type="alert_event",
        target_id=str(event_id),
        status="success",
        details=evt.message,
        client_ip=client_ip,
    )
    return evt


# --- Alert Webhooks (Discord / Slack / HTTP) ---

@router.get("/api/v1/alerts/webhooks", response_model=list[WebhookOut])
def list_webhooks(_: User = Depends(require_role("viewer")), db: Session = Depends(get_db)):
    hooks = db.query(WebhookEndpoint).order_by(WebhookEndpoint.id.asc()).all()
    return [serialize_webhook(h) for h in hooks]


@router.post("/api/v1/alerts/webhooks", response_model=WebhookOut, status_code=status.HTTP_201_CREATED)
def create_webhook(
    payload: WebhookCreate,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    if db.query(WebhookEndpoint).filter(WebhookEndpoint.name == payload.name).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Un webhook avec ce nom existe déjà")
    hook = WebhookEndpoint(**payload.model_dump())
    db.add(hook)
    db.commit()
    db.refresh(hook)
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="WEBHOOK_CREATE",
        target_type="webhook",
        target_id=hook.name,
        status="success",
        details=f"provider={hook.provider}, min_severity={hook.min_severity}",
        client_ip=client_ip,
    )
    return serialize_webhook(hook)


@router.patch("/api/v1/alerts/webhooks/{hook_id}", response_model=WebhookOut)
def update_webhook(
    hook_id: int,
    payload: WebhookUpdate,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    hook = db.query(WebhookEndpoint).filter(WebhookEndpoint.id == hook_id).first()
    if not hook:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook introuvable")
    for field in ("provider", "url", "min_severity", "enabled"):
        val = getattr(payload, field)
        if val is not None:
            setattr(hook, field, val)
    db.commit()
    db.refresh(hook)
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="WEBHOOK_UPDATE",
        target_type="webhook",
        target_id=hook.name,
        status="success",
        details=f"enabled={hook.enabled}, min_severity={hook.min_severity}",
        client_ip=client_ip,
    )
    return serialize_webhook(hook)


@router.post("/api/v1/alerts/webhooks/{hook_id}/test")
def test_webhook(
    hook_id: int,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    hook = db.query(WebhookEndpoint).filter(WebhookEndpoint.id == hook_id).first()
    if not hook:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook introuvable")

    sample_event = {
        "rule_name": "Test Notification KVM Orbit",
        "target_name": "kvm-host",
        "severity": "warning",
        "value": 85.0,
        "threshold": 80.0,
        "message": f"[TEST] Vérification de l'intégration {hook.provider} déclenchée par {admin.username}.",
    }
    ok, detail = post_webhook_event(hook, sample_event)
    db.commit()
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="WEBHOOK_TEST",
        target_type="webhook",
        target_id=hook.name,
        status="success" if ok else "error",
        details=detail,
        client_ip=client_ip,
    )
    if not ok:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Échec envoi webhook : {detail}")
    return {"status": "ok", "detail": detail, "webhook": serialize_webhook(hook)}


@router.delete("/api/v1/alerts/webhooks/{hook_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_webhook(
    hook_id: int,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    hook = db.query(WebhookEndpoint).filter(WebhookEndpoint.id == hook_id).first()
    if not hook:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook introuvable")
    name = hook.name
    db.delete(hook)
    db.commit()
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="WEBHOOK_DELETE",
        target_type="webhook",
        target_id=name,
        status="success",
        client_ip=client_ip,
    )


@router.websocket("/ws/telemetry")
async def telemetry_websocket(websocket: WebSocket, token: str = Query(default="")):
    try:
        decode_token(token)
    except HTTPException:
        await websocket.close(code=1008)
        return

    telemetry = websocket.app.state.telemetry
    await telemetry.register_ws(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        telemetry.unregister_ws(websocket)
    except Exception:
        telemetry.unregister_ws(websocket)
