"""Tests for password security, audit CSV/JSON export, and alert webhooks."""

from unittest.mock import patch


def _auth_header(client, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_default_password_detection_and_change_password(client):
    # Initially admin uses default password admin123
    login_resp = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert login_resp.status_code == 200
    body = login_resp.json()
    assert body["user"]["using_default_password"] is True
    headers = {"Authorization": f"Bearer {body['access_token']}"}

    sec_before = client.get("/api/v1/auth/security-status", headers=headers)
    assert sec_before.status_code == 200
    sec_data = sec_before.json()
    assert sec_data["using_default_password"] is True
    risk_names = [a["username"] for a in sec_data["default_accounts_at_risk"]]
    assert "admin" in risk_names
    assert "operator" in risk_names

    # Reject wrong current password
    bad = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "wrong", "new_password": "StrongVicePassword!2026"},
    )
    assert bad.status_code == 400

    # Reject trivial / default password as new password
    trivial = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "admin123", "new_password": "operator123"},
    )
    assert trivial.status_code == 422

    # Change admin password cleanly
    ok = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": "admin123", "new_password": "StrongVicePassword!2026"},
    )
    assert ok.status_code == 200
    assert ok.json()["using_default_password"] is False

    # Old password no longer works, new password reports using_default_password=False
    old_try = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert old_try.status_code == 401

    new_try = client.post("/api/v1/auth/login", json={"username": "admin", "password": "StrongVicePassword!2026"})
    assert new_try.status_code == 200
    assert new_try.json()["user"]["using_default_password"] is False

    sec_after = client.get("/api/v1/auth/security-status", headers=headers)
    assert sec_after.status_code == 200
    assert sec_after.json()["using_default_password"] is False
    assert "admin" not in [a["username"] for a in sec_after.json()["default_accounts_at_risk"]]


def test_audit_export_csv_and_json(client):
    headers = _auth_header(client, "viewer", "viewer123")

    csv_resp = client.get("/api/v1/audit/export?format=csv", headers=headers)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    csv_text = csv_resp.content.decode("utf-8-sig")
    assert "id,timestamp,username,role,action,target_type,target_id,status,details,client_ip" in csv_text
    assert "LOGIN" in csv_text

    json_resp = client.get("/api/v1/audit/export?format=json&action=AUDIT_EXPORT", headers=headers)
    assert json_resp.status_code == 200
    assert "application/json" in json_resp.headers["content-type"]
    rows = json_resp.json()
    assert len(rows) >= 1
    assert rows[0]["action"] == "AUDIT_EXPORT"


def test_webhook_crud_test_and_alert_dispatch(client):
    admin_h = _auth_header(client, "admin", "admin123")
    op_h = _auth_header(client, "operator", "operator123")

    # Operator cannot create webhooks (admin only)
    denied = client.post(
        "/api/v1/alerts/webhooks",
        headers=op_h,
        json={"name": "ops-discord", "provider": "discord", "url": "https://discord.com/api/webhooks/123456/abcdef123456"},
    )
    assert denied.status_code == 403

    # Admin creates Discord and Slack webhooks
    d_resp = client.post(
        "/api/v1/alerts/webhooks",
        headers=admin_h,
        json={
            "name": "discord-alerts",
            "provider": "discord",
            "url": "https://discord.com/api/webhooks/999999999/secret-token-value",
            "min_severity": "warning",
            "enabled": True,
        },
    )
    assert d_resp.status_code == 201, d_resp.text
    hook_id = d_resp.json()["id"]
    assert "secret-token-value" not in d_resp.json()["masked_url"]

    # Test webhook endpoint with mocked httpx.post
    with patch("app.services.webhook_service.httpx.post") as mock_post:
        mock_post.return_value.status_code = 204
        mock_post.return_value.text = ""
        test_resp = client.post(f"/api/v1/alerts/webhooks/{hook_id}/test", headers=admin_h)
        assert test_resp.status_code == 200, test_resp.text
        assert test_resp.json()["webhook"]["last_status"] == "ok"
        assert mock_post.call_count == 1
        sent_json = mock_post.call_args.kwargs["json"]
        assert "embeds" in sent_json
        assert sent_json["username"] == "KVM Orbit Vice Edition"

    # Trigger an alert via memory_percent rule and verify automatic webhook dispatch
    rule_resp = client.post(
        "/api/v1/alerts/rules",
        headers=admin_h,
        json={"name": "Always trigger MEM host", "scope": "host", "metric": "memory_percent", "threshold": 1.0, "severity": "critical"},
    )
    assert rule_resp.status_code == 201

    with patch("app.services.webhook_service.httpx.post") as mock_post:
        mock_post.return_value.status_code = 200
        mock_post.return_value.text = "ok"
        collect_resp = client.post("/api/v1/monitoring/collect-now", headers=op_h)
        assert collect_resp.status_code == 200
        assert mock_post.call_count >= 1

    # Pause & delete webhook
    patch_resp = client.patch(f"/api/v1/alerts/webhooks/{hook_id}", headers=admin_h, json={"enabled": False})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["enabled"] is False

    del_resp = client.delete(f"/api/v1/alerts/webhooks/{hook_id}", headers=admin_h)
    assert del_resp.status_code == 204
