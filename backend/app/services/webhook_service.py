"""Webhook notification dispatcher for Discord, Slack, and generic HTTP receivers."""

from datetime import datetime, timezone
import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..models import WebhookEndpoint

logger = logging.getLogger("kvm_orbit.webhooks")

SEVERITY_LEVELS = {
    "info": 1,
    "warning": 2,
    "critical": 3,
}

DISCORD_COLORS = {
    "info": 0x00F0FF,
    "warning": 0xFF9E44,
    "critical": 0xFF2E93,
}

SLACK_COLORS = {
    "info": "#00f0ff",
    "warning": "#ff9e44",
    "critical": "#ff2e93",
}


def mask_webhook_url(url: str) -> str:
    """Redact secret token path from webhook URLs for safe API display."""
    if len(url) <= 28:
        return url[:10] + "***"
    parts = url.split("/", 3)
    if len(parts) >= 4 and parts[3]:
        tail = parts[3]
        return f"{parts[0]}//{parts[2]}/{tail[:10]}...{tail[-4:]}"
    return url[:24] + "..."


def serialize_webhook(hook: WebhookEndpoint) -> dict[str, Any]:
    return {
        "id": hook.id,
        "name": hook.name,
        "provider": hook.provider,
        "masked_url": mask_webhook_url(hook.url),
        "min_severity": hook.min_severity,
        "enabled": hook.enabled,
        "last_status": hook.last_status,
        "last_error": hook.last_error,
        "last_sent_at": hook.last_sent_at,
        "created_at": hook.created_at,
    }


def build_webhook_payload(provider: str, alert_event: dict[str, Any]) -> dict[str, Any]:
    """Build a provider-specific JSON payload for Discord, Slack, or generic webhooks."""
    sev = str(alert_event.get("severity", "warning")).lower()
    rule_name = alert_event.get("rule_name", "Alerte KVM Orbit")
    target = alert_event.get("target_name", "hypervisor")
    message = alert_event.get("message", "")
    value = alert_event.get("value", 0)
    threshold = alert_event.get("threshold", 0)
    now_iso = datetime.now(timezone.utc).isoformat()

    if provider == "discord":
        return {
            "username": "KVM Orbit Vice Edition",
            "embeds": [
                {
                    "title": f"[{sev.upper()}] {rule_name}",
                    "description": message,
                    "color": DISCORD_COLORS.get(sev, 0xFF2E93),
                    "fields": [
                        {"name": "Cible", "value": str(target), "inline": True},
                        {"name": "Valeur / Seuil", "value": f"{value}% (seuil {threshold}%)", "inline": True},
                    ],
                    "timestamp": now_iso,
                }
            ],
        }

    if provider == "slack":
        return {
            "text": f"*[KVM Orbit · {sev.upper()}]* {message}",
            "attachments": [
                {
                    "color": SLACK_COLORS.get(sev, "#ff2e93"),
                    "fields": [
                        {"title": "Règle", "value": str(rule_name), "short": True},
                        {"title": "Cible", "value": str(target), "short": True},
                        {"title": "Mesure", "value": f"{value}% >= {threshold}%", "short": True},
                    ],
                }
            ],
        }

    return {
        "source": "kvm-orbit",
        "timestamp": now_iso,
        "severity": sev,
        "rule_name": rule_name,
        "target_name": target,
        "value": value,
        "threshold": threshold,
        "message": message,
    }


def post_webhook_event(hook: WebhookEndpoint, alert_event: dict[str, Any], *, timeout: float = 4.0) -> tuple[bool, str]:
    """Send a single alert event to a webhook and update status columns on the model."""
    payload = build_webhook_payload(hook.provider, alert_event)
    hook.last_sent_at = datetime.now(timezone.utc)
    try:
        resp = httpx.post(hook.url, json=payload, timeout=timeout)
        if 200 <= resp.status_code < 300:
            hook.last_status = "ok"
            hook.last_error = ""
            return True, f"HTTP {resp.status_code}"
        hook.last_status = "error"
        hook.last_error = f"HTTP {resp.status_code}: {resp.text[:160]}"
        return False, hook.last_error
    except Exception as exc:
        hook.last_status = "error"
        hook.last_error = str(exc)[:200]
        return False, hook.last_error


def dispatch_alert_webhooks(db: Session, alert_events: list[dict[str, Any]]) -> int:
    """Dispatch triggered alerts to all enabled webhooks meeting the severity threshold."""
    if not alert_events:
        return 0
    hooks = db.query(WebhookEndpoint).filter(WebhookEndpoint.enabled.is_(True)).all()
    if not hooks:
        return 0

    sent_count = 0
    for evt in alert_events:
        evt_level = SEVERITY_LEVELS.get(str(evt.get("severity", "warning")).lower(), 2)
        for hook in hooks:
            hook_level = SEVERITY_LEVELS.get(hook.min_severity.lower(), 2)
            if evt_level < hook_level:
                continue
            ok, err = post_webhook_event(hook, evt)
            if ok:
                sent_count += 1
            else:
                logger.warning("Echec envoi webhook '%s' (%s): %s", hook.name, hook.provider, err)
    return sent_count
