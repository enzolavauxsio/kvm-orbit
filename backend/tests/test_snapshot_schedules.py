"""Tests for scheduled snapshots, automatic retention rotation, and manual snapshot preservation."""

from tests.conftest import login_headers


def test_snapshot_schedule_retention_and_rbac(client):
    viewer_h = login_headers(client, "viewer", "viewer123")
    op_h = login_headers(client, "operator", "operator123")

    # Viewer cannot create schedule
    assert (
        client.post(
            "/api/v1/schedules/snapshots",
            headers=viewer_h,
            json={"name": "Nightly", "vm_name": "ubuntu-app-01", "interval_minutes": 60, "retention_count": 2},
        ).status_code
        == 403
    )

    # Create manual snapshot that must NEVER be pruned by retention
    assert (
        client.post(
            "/api/v1/vms/ubuntu-app-01/snapshots",
            headers=op_h,
            json={"name": "manual-keep", "description": "Manual baseline"},
        ).status_code
        == 201
    )

    # Create schedule with retention_count=2
    sched_resp = client.post(
        "/api/v1/schedules/snapshots",
        headers=op_h,
        json={
            "name": "Auto Alpine",
            "vm_name": "ubuntu-app-01",
            "interval_minutes": 60,
            "retention_count": 2,
            "prefix": "auto",
            "enabled": True,
        },
    )
    assert sched_resp.status_code == 201, sched_resp.text
    sched_id = sched_resp.json()["id"]

    # Run 3 times -> 3rd run must prune 1st auto snapshot and keep 2 auto snapshots + manual-keep
    r1 = client.post(f"/api/v1/schedules/snapshots/{sched_id}/run", headers=op_h)
    r2 = client.post(f"/api/v1/schedules/snapshots/{sched_id}/run", headers=op_h)
    r3 = client.post(f"/api/v1/schedules/snapshots/{sched_id}/run", headers=op_h)
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 200
    assert len(r3.json()["pruned"]) == 1

    snaps = client.get("/api/v1/vms/ubuntu-app-01/snapshots", headers=viewer_h).json()
    auto_snaps = [s["name"] for s in snaps if s["name"].startswith("auto-")]
    assert len(auto_snaps) == 2
    assert any(s["name"] == "manual-keep" for s in snaps)

    # Update & delete schedule
    upd = client.patch(
        f"/api/v1/schedules/snapshots/{sched_id}",
        headers=op_h,
        json={"enabled": False, "retention_count": 4},
    )
    assert upd.status_code == 200
    assert upd.json()["enabled"] is False
    assert upd.json()["retention_count"] == 4

    assert client.delete(f"/api/v1/schedules/snapshots/{sched_id}", headers=op_h).status_code == 204
