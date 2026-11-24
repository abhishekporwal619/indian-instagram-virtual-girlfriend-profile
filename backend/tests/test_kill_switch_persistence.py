"""Global kill-switch persistence (docs/AUDIT_CHAIN_REVIEW.md finding #5, H5).

A kill must survive a process restart and reload_settings(): it is stored in the
``system_state`` table and read back before any generation path can run.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import get_settings, reload_settings
from app.db import get_engine, persist_kill_switch, read_kill_switch
from app.models import AuditLog, SystemState


@pytest.fixture(autouse=True)
def _clean_kill_state(db_init):
    """Fresh DB per test; drop any cached settings before and after each test."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _stored_value():
    with Session(get_engine()) as s:
        return s.exec(
            select(SystemState.value).where(SystemState.key == "global_kill_switch")
        ).first()


def test_kill_switch_survives_restart_and_reload():
    persist_kill_switch(True)
    assert _stored_value() == "true"

    # Simulate a fresh process: discard the lru_cached Settings instance.
    get_settings.cache_clear()
    assert get_settings().global_kill_switch is True

    # reload_settings() must re-read the persisted value, not the default.
    assert reload_settings().global_kill_switch is True
    assert get_settings().global_kill_switch is True


def test_kill_switch_off_when_never_persisted():
    get_settings.cache_clear()
    assert read_kill_switch() is False
    assert reload_settings().global_kill_switch is False


def test_toggle_persists_each_transition():
    for expected in (True, False, True):
        persist_kill_switch(expected)
        get_settings.cache_clear()
        assert read_kill_switch() is expected
        assert get_settings().global_kill_switch is expected


def test_health_reports_persisted_value_not_stale_cache():
    from app.main import app

    persist_kill_switch(True)
    get_settings.cache_clear()
    # Prime the in-process cache with a *stale* value on purpose.
    get_settings().global_kill_switch = False

    with TestClient(app) as client:
        assert client.get("/api/health").json()["global_kill_switch"] is True


def test_endpoint_persists_kill_and_writes_audit_row():
    from app.main import app

    with TestClient(app) as client:
        r = client.post("/api/kill-switch", json={"global_kill": True, "kill": True})
        assert r.status_code == 200
        assert r.json()["global_kill_switch"] is True
        assert _stored_value() == "true"
        assert get_settings().global_kill_switch is True  # read sites see it now

        with Session(get_engine()) as s:
            rows = s.exec(
                select(AuditLog).where(AuditLog.action == "kill_switch")
            ).all()
        assert any(
            r.subject_id == "global" and r.payload_hash for r in rows
        ), "kill_switch audit row with hashed payload must exist"

        # A fresh process still sees the kill.
        get_settings.cache_clear()
        assert get_settings().global_kill_switch is True
        assert client.get("/api/health").json()["global_kill_switch"] is True


def test_all_four_read_sites_see_persisted_value():
    persist_kill_switch(True)
    get_settings.cache_clear()

    from app.config import get_settings as site_get_settings
    from app.services import inbound, publisher, scheduler
    from app.services import content_service

    assert site_get_settings().global_kill_switch is True
    assert content_service.get_settings().global_kill_switch is True
    assert inbound.get_settings().global_kill_switch is True
    assert publisher.get_settings().global_kill_switch is True
    assert scheduler.get_settings().global_kill_switch is True
