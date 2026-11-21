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
