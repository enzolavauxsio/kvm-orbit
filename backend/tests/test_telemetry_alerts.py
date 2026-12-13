"""Tests for telemetry collection, metric history, alert rule evaluation, and alert acknowledgement."""

from tests.conftest import login_headers


def test_telemetry_and_alert_trigger_flow(client):
    admin_h = login_headers(client, "admin", "admin123")
    op_h = login_headers(client, "operator", "operator123")

    # Create a low threshold alert rule guaranteed to trigger on mock VM RAM (~62%)
    rule = client.post(
        "/api/v1/alerts/rules",
        headers=admin_h,
        json={
            "name": "Test RAM VM > 10%",
            "scope": "vm",
            "metric": "memory_percent",
            "threshold": 10.0,
            "severity": "warning",
            "enabled": True,
        },
    )
    assert rule.status_code == 201

    # Trigger two telemetry collections to compute deltas
    c1 = client.post("/api/v1/monitoring/collect-now", headers=op_h)
    assert c1.status_code == 200
    c2 = client.post("/api/v1/monitoring/collect-now", headers=op_h)
    assert c2.status_code == 200
    data = c2.json()
    assert data["host"]["cpu_percent"] >= 0.0
    assert "ubuntu-app-01" in data["vms"]

    # History contains samples
    hist = client.get("/api/v1/monitoring/history?scope=host", headers=admin_h).json()
    assert len(hist) >= 2

    # Alert event was created and can be acknowledged
    events = client.get("/api/v1/alerts/events?unacknowledged_only=true", headers=admin_h).json()
    matching = [e for e in events if e["rule_name"] == "Test RAM VM > 10%"]
    assert len(matching) >= 1

    ack = client.post(f"/api/v1/alerts/events/{matching[0]['id']}/acknowledge", headers=op_h)
    assert ack.status_code == 200
    assert ack.json()["acknowledged"] is True
    assert ack.json()["acknowledged_by"] == "operator"
