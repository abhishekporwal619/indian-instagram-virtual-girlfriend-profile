"""Decision C7 — arming the draft scheduler is an explicit, audited operator action.

The switch defaults to OFF (``STUDIO_ARM_SCHEDULER`` unset). Turning it on must be a
deliberate call with ``confirm=true``, must survive a restart (persisted, not just a
settings cache), and must never create or publish content by itself.
"""

from __future__ import annotations

import pytest
from app.db import read_scheduler_armed
from app.models import AuditLog, ContentItem
from fastapi.testclient import TestClient
from sqlmodel import Session, select


@pytest.fixture()
def client(monkeypatch, db_init):
    """App with a *paused but started* APScheduler.

    APScheduler only computes ``next_run_time`` for a running scheduler (a stopped one
    stores jobs tentatively), so the scheduler fixture that suppresses ``start`` cannot
    observe arming at all. Start it paused instead: no trigger can fire, but the real
    scheduling state is visible — which is exactly what ``/api/system/scheduler`` reports.
    """
    from app import main as app_main

    sched = app_main.scheduler
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    with TestClient(app_main.app) as c:
        sched.scheduler.start(paused=True)
        sched._started = True
        try:
            yield c
        finally:
            sched._started = False
            sched.scheduler.shutdown(wait=False)


def test_default_is_disarmed_and_unconfirmed_arm_is_rejected(client):
    state = client.get("/api/system/scheduler").json()
    assert state["switch_armed"] is False
    assert state["will_fire"] is False

    # No confirmation -> refused, and nothing changed.
    r = client.post("/api/system/scheduler", json={"armed": True})
    assert r.status_code == 422
    assert "confirm" in r.json()["detail"].lower()
    assert client.get("/api/system/scheduler").json()["switch_armed"] is False
    assert read_scheduler_armed() is False


def test_arming_persists_arms_jobs_and_audits(client):
    before_items = _count(ContentItem)

    r = client.post("/api/system/scheduler", json={"armed": True, "confirm": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["switch_armed"] is True
    assert body["registered_jobs"] > 0
    assert body["armed_jobs"] == body["registered_jobs"]
    assert body["will_fire"] is True
    assert all(job["armed"] and job["next_run"] for job in body["jobs"])

    # Persisted, so the decision survives a settings reload / process restart.
    from app.config import reload_settings

    reload_settings()
    assert read_scheduler_armed() is True

    # The Schedule tab now reports a real next run instead of a projection.
    for row in client.get("/api/schedules").json():
        assert row["will_run_automatically"] is True, row
        assert row["next_run"] and row["blocked_by"] == []

    # Arming schedules drafts; it does not generate anything by itself.
    assert _count(ContentItem) == before_items

    audit = _latest_audit("scheduler_arm_change")
    assert audit is not None
    assert audit.detail["to"] is True and audit.detail["from"] is False


def test_disarm_pauses_jobs_again(client):
    assert client.post(
        "/api/system/scheduler", json={"armed": True, "confirm": True}
    ).json()["switch_armed"] is True

    r = client.post("/api/system/scheduler", json={"armed": False, "confirm": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["switch_armed"] is False
    assert body["armed_jobs"] == 0
    assert body["will_fire"] is False
    assert all(job["next_run"] is None for job in body["jobs"])

    for row in client.get("/api/schedules").json():
        assert row["next_run"] is None
        assert row["will_run_automatically"] is False
        assert "scheduler_disarmed" in row["blocked_by"]
    assert _latest_audit("scheduler_arm_change").detail["to"] is False


def test_arming_is_refused_while_the_kill_switch_is_on(client):
    from app.db import persist_kill_switch

    persist_kill_switch(True)
    try:
        r = client.post("/api/system/scheduler", json={"armed": True, "confirm": True})
        assert r.status_code == 409
        assert "kill switch" in r.json()["detail"].lower()
        assert client.get("/api/system/scheduler").json()["switch_armed"] is False
    finally:
        persist_kill_switch(False)


def test_manual_mode_still_blocks_an_armed_scheduler(client):
    """Arming is not a bypass: Manual mode skips the fire, honestly labelled."""
    assert client.post(
        "/api/system/scheduler", json={"armed": True, "confirm": True}
    ).status_code == 200
    assert client.post("/api/system/mode", json={"mode": "manual"}).status_code == 200

    rows = client.get("/api/schedules").json()
    assert rows
    for row in rows:
        assert "automation_mode_manual" in row["blocked_by"]
        assert row["will_run_automatically"] is False


# --- helpers ---------------------------------------------------------------

def _count(model) -> int:
    from app.db import get_engine

    with Session(get_engine()) as s:
        return len(s.exec(select(model)).all())


def _latest_audit(action: str) -> AuditLog | None:
    from app.db import get_engine

    with Session(get_engine()) as s:
        return s.exec(
            select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id.desc())
        ).first()