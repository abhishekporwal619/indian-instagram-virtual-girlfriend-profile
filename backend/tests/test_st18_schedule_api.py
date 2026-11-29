"""ST-18: schedule cadence UI API checks (regression for broken first draft)."""

from datetime import UTC

import pytest
from app.config import get_settings
from app.models import ContentItem, ScheduleRun
from fastapi.testclient import TestClient
from sqlmodel import Session, select


@pytest.fixture()
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    with TestClient(app_main.app) as c:
        yield c


def test_schedule_preview_reports_real_scheduler_state(client):
    """Next run must come from APScheduler, never a client-side projection."""
    before = client.get("/api/schedules")
    assert before.status_code == 200
    rows = before.json()
    assert rows
    for row in rows:
        # Jobs are registered paused (next_run_time=None): next_run is honestly empty
        # and the projection is exposed separately, plus the reason it is blocked.
        assert row["next_run"] is None
        assert row["will_run_automatically"] is False
        assert "no_scheduler_job" in row["blocked_by"] or "job_registered_paused" in row["blocked_by"]
        assert row["projected_slot"]

    slug = rows[0]["slug"]
    r = client.patch(f"/api/schedules/{slug}", json={
        "enabled": True,
        "every_days": 7,
        "time": "11:30",
    })
    assert r.status_code == 200, r.text
    assert r.json()["every_days"] == 7
    assert r.json()["time"] == "11:30"
    assert r.json()["next_run"] is None
    assert r.json()["projected_slot"].endswith("T11:30:00+00:00")

    after = {row["slug"]: row for row in client.get("/api/schedules").json()}[slug]
    single = client.get(f"/api/schedules/{slug}").json()
    for row in (after, single):
        assert row["every_days"] == 7
        assert row["time"] == "11:30"
        assert row["next_run"] is None
        assert row["projected_slot"].endswith("T11:30:00+00:00")


def test_schedule_reports_paused_job_when_scheduler_has_one(client, monkeypatch):
    """A registered-but-paused job is reported as such, not as an upcoming run."""
    slug = client.get("/api/schedules").json()[0]["slug"]

    def fake_job_state(_slug):
        return {"exists": True, "paused": True, "next_run": None}

    monkeypatch.setattr(client.app.state.scheduler, "job_state", fake_job_state)
    row = client.get(f"/api/schedules/{slug}").json()
    assert row["next_run"] is None
    assert "job_registered_paused" in row["blocked_by"]
    assert row["will_run_automatically"] is False


def test_schedule_reports_armed_job_next_run(client, monkeypatch):
    """When the scheduler really has a next fire time, it is surfaced verbatim."""
    slug = client.get("/api/schedules").json()[0]["slug"]
    monkeypatch.setattr(client.app.state.scheduler, "job_state", lambda _slug: {
        "exists": True, "paused": False, "next_run": "2027-01-04T09:00:00+00:00",
    })
    row = client.get(f"/api/schedules/{slug}").json()
    assert row["next_run"] == "2027-01-04T09:00:00+00:00"
    assert row["blocked_by"] == []
    assert row["will_run_automatically"] is True


def test_scheduler_status_counts_armed_jobs(client, monkeypatch):
    """`running` alone is misleading: the thread can be up with zero armed jobs."""
    sched = client.app.state.scheduler
    monkeypatch.setattr(sched, "_started", True)

    class _Job:
        def __init__(self, jid, nxt):
            self.id, self.next_run_time = jid, nxt

    from datetime import datetime
    jobs = [_Job("persona:a", None), _Job("persona:b", datetime(2027, 1, 4, tzinfo=UTC))]
    monkeypatch.setattr(sched.scheduler, "get_jobs", lambda: jobs)

    st = sched.status()
    assert st["running"] is True
    assert st["registered_jobs"] == 2
    assert st["armed_jobs"] == 1
    assert st["will_fire"] is True
    assert [j["armed"] for j in st["jobs"]] == [False, True]

    monkeypatch.setattr(sched.scheduler, "get_jobs", lambda: jobs[:1])
    st = sched.status()
    assert st["armed_jobs"] == 0 and st["will_fire"] is False


def test_unknown_persona_and_invalid_cadence(client):
    assert client.get("/api/schedules/nobody").status_code == 404
    assert client.patch("/api/schedules/nobody", json={"enabled": False}).status_code == 404

    slug = client.get("/api/schedules").json()[0]["slug"]
    assert client.patch(f"/api/schedules/{slug}", json={"every_days": 0}).status_code == 422
    assert client.patch(f"/api/schedules/{slug}", json={"time": "25:99"}).status_code == 422
    assert client.patch(f"/api/schedules/{slug}", json={"enabled": "yes"}).status_code == 422


def test_run_now_creates_draft_only_schedule_run(client, monkeypatch):
    monkeypatch.setattr(
        client.app.state.scheduler.content, "generate",
        lambda *args, **kwargs: ["draft-item"],
    )
    r = client.post("/api/schedule/run")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["runs"]
    assert all(run["status"] == "queued" for run in body["runs"])
    assert "no publishing" in body["message"]

    from app.db import get_engine
    with Session(get_engine()) as s:
        runs = s.exec(select(ScheduleRun)).all()
        assert len(runs) == len(body["runs"])
        assert all(run.trigger == "manual" for run in runs)
        assert all(run.items_created == 2 and run.ok for run in runs)
        assert all(item.status != "published" for item in s.exec(select(ContentItem)).all())


def test_run_now_respects_kill_switch(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "global_kill_switch", True)
    r = client.post("/api/schedule/run")
    assert r.status_code == 403
    assert "kill switch" in r.json()["detail"].lower()
