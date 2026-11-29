"""Scheduler generates drafts only; never publishes; kill switch halts it."""

from __future__ import annotations

from app.services import scheduler as scheduler_mod
from app.services.content_service import KilledError


def test_scheduler_job_generates_drafts_only(persona, monkeypatch):
    calls = []

    def fake_generate(self, slug, kind, prompt=None, batch_size=1, actor="system:scheduler"):
        calls.append((slug, kind, actor))
        return ["id"]

    monkeypatch.setattr(scheduler_mod.ContentService, "generate", fake_generate)
    svc = scheduler_mod.SchedulerService()
    svc._run_job(persona.slug)
    assert (persona.slug, "caption", "system:scheduler") in calls
    assert (persona.slug, "image", "system:scheduler") in calls
    assert all(kind in {"caption", "image"} for _, kind, _ in calls)  # no video/reply/publish


def test_scheduler_respects_kill_switch(persona, monkeypatch):
    from app.config import get_settings

    def fake_generate(*a, **k):
        raise AssertionError("should not run while killed")

    monkeypatch.setattr(scheduler_mod.ContentService, "generate", fake_generate)
    old = get_settings().global_kill_switch
    get_settings().global_kill_switch = True
    try:
        svc = scheduler_mod.SchedulerService()
        svc._run_job(persona.slug)  # must return without generating
    finally:
        get_settings().global_kill_switch = old


def _sync(svc, monkeypatch, arm, persona):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "arm_scheduler", arm, raising=False)
    from sqlmodel import Session
    from app.db import get_engine

    with Session(get_engine()) as session:
        return svc.sync_jobs(session)


def test_sync_jobs_ignores_unarmed_by_default(persona, monkeypatch):
    """Shipped default: jobs exist but stay paused, so nothing fires unattended."""
    svc = scheduler_mod.SchedulerService()
    _sync(svc, monkeypatch, False, persona)
    job = svc.scheduler.get_job(f"drafts:{persona.slug}")
    assert job is not None
    assert job.next_run_time is None
    assert svc.job_state(persona.slug)["paused"] is True


def test_sync_jobs_arms_at_configured_clock_time(persona, monkeypatch):
    """When armed, the first run is the persona's HH:MM (UTC), not process start time."""
    svc = scheduler_mod.SchedulerService()
    svc.scheduler.start(paused=True)  # APScheduler only exposes next_run_time once running
    try:
        _sync(svc, monkeypatch, True, persona)
        job = svc.scheduler.get_job(f"drafts:{persona.slug}")
    finally:
        svc.scheduler.shutdown(wait=False)
    assert job is not None and job.next_run_time is not None
    hh, mm = scheduler_mod.cadence_clock(persona.cadence)
    assert (job.next_run_time.hour, job.next_run_time.minute) == (hh, mm)


def test_sync_jobs_drops_disabled_cadence(persona, monkeypatch):
    """`enabled: false` must actually remove the job, not just cosmetically report it."""
    from sqlmodel import Session, select
    from app.db import get_engine
    from app.models import Persona

    svc = scheduler_mod.SchedulerService()
    _sync(svc, monkeypatch, True, persona)
    assert svc.scheduler.get_job(f"drafts:{persona.slug}") is not None

    with Session(get_engine()) as session:
        p = session.exec(select(Persona).where(Persona.slug == persona.slug)).first()
        p.cadence = {**(p.cadence or {}), "enabled": False}
        session.add(p)
        session.commit()
        svc.sync_jobs(session)

    assert svc.scheduler.get_job(f"drafts:{persona.slug}") is None


def test_cadence_clock_falls_back_on_garbage():
    assert scheduler_mod.cadence_clock({"time": "07:45"}) == (7, 45)
    assert scheduler_mod.cadence_clock({"time": "not-a-time"}) == (9, 0)
    assert scheduler_mod.cadence_clock(None) == (9, 0)
