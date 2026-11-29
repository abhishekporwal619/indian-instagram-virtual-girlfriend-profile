"""Operator-selectable manual/assisted mode (GUARDRAILS H4)."""

from __future__ import annotations

import pytest


@pytest.fixture()
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    app_main.seed_personas()
    with __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(app_main.app) as c:
        yield c


def test_default_mode_is_assisted_but_never_publishes(client):
    r = client.get("/api/system/mode")
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "assisted"
    assert body["options"] == ["manual", "assisted"]
    assert body["scheduled_drafts_enabled"] is True
    assert body["approval_required"] is True
    assert body["unattended_publish"] is False


def test_mode_round_trip_and_audit(client):
    r = client.post("/api/system/mode", json={"mode": "MANUAL"})
    assert r.status_code == 200
    assert r.json()["mode"] == "manual"
    assert r.json()["previous"] == "assisted"

    assert client.get("/api/system/mode").json()["mode"] == "manual"
    health = client.get("/api/health").json()
    assert health["automation_mode"] == "manual"

    audit = client.get("/api/audit?action=automation_mode_changed&limit=5").json()
    assert any(row["detail"].get("to") == "manual" for row in audit)


def test_invalid_mode_rejected(client):
    r = client.post("/api/system/mode", json={"mode": "autopilot"})
    assert r.status_code == 400
    assert client.get("/api/system/mode").json()["mode"] == "assisted"


def test_manual_mode_suppresses_cron_but_not_run_now(client, monkeypatch):
    from app.services import scheduler as sched

    client.post("/api/system/mode", json={"mode": "manual"})
    called = []
    svc = sched.SchedulerService()
    monkeypatch.setattr(svc.content, "generate", lambda *a, **k: called.append(a) or [])
    monkeypatch.setattr(sched, "read_automation_mode", lambda: "manual")

    svc._run_job("ananya-iyer", trigger="cron")
    assert called == [], "manual mode must not generate unattended drafts"

    # Operator-triggered drafts are allowed; publishing still needs approval.
    svc._run_job("ananya-iyer", trigger="manual")
    assert len(called) == 2, "run-now must still generate caption + image drafts"
