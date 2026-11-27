"""ST-18: schedule cadence UI API checks (regression for broken first draft)."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import get_settings
from app.models import ContentItem, ScheduleRun


@pytest.fixture()
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    with TestClient(app_main.app) as c:
        yield c


def test_schedule_preview_matches_persisted_cadence(client):
    before = client.get("/api/schedules")
    assert before.status_code == 200
    rows = before.json()
    assert rows and all(row["next_run"] for row in rows)

    slug = rows[0]["slug"]
    r = client.patch(f"/api/schedules/{slug}", json={
        "enabled": True,
        "every_days": 7,
        "time": "11:30",
    })
    assert r.status_code == 200, r.text
    assert r.json()["every_days"] == 7
    assert r.json()["time"] == "11:30"
    assert r.json()["next_run"]

    after = {row["slug"]: row for row in client.get("/api/schedules").json()}[slug]
    single = client.get(f"/api/schedules/{slug}").json()
    for row in (after, single):
        assert row["every_days"] == 7
        assert row["time"] == "11:30"
        assert row["next_run"].endswith("T11:30:00+00:00")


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
