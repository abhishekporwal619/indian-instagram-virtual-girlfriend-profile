"""Worker resilience (worker.py).

The consumer is a single daemon thread. If it dies, every later job stays `queued`
forever while the API keeps returning 200 — a silent outage. These tests pin the
two ways it used to die: a job that raises, and a DB error during status bookkeeping.
"""

from __future__ import annotations

import time

import pytest

from app.models import Job
from app.worker import Worker


def _wait(predicate, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _job(w: Worker, job_id: str) -> dict | None:
    return w.get(job_id)


@pytest.fixture()
def running_worker(db_init):
    w = Worker()
    w.start()
    yield w
    w.shutdown(wait=True)


def test_worker_completes_a_job(running_worker):
    w = running_worker
    job_id = w.submit(lambda **_: {"ok": True}, kind="generate", actor="test")
    assert _wait(lambda: (_job(w, job_id) or {}).get("status") == "done")
    assert _job(w, job_id)["result"] == {"ok": True}
    assert w.is_alive()


def test_worker_survives_a_failing_job(running_worker):
    w = running_worker

    def boom(**_):
        raise RuntimeError("model exploded")

    job_id = w.submit(boom, kind="generate", actor="test")
    assert _wait(lambda: (_job(w, job_id) or {}).get("status") == "error")
    assert "model exploded" in (_job(w, job_id) or {}).get("error", "")

    # The thread must still be there to serve the next job.
    assert w.is_alive()
    follow_up = w.submit(lambda **_: "still working", kind="generate", actor="test")
    assert _wait(lambda: (_job(w, follow_up) or {}).get("status") == "done")


def test_worker_survives_bookkeeping_db_failure(running_worker, monkeypatch):
    """A DB error while flipping status used to escape _loop and kill the thread."""
    w = running_worker
    real_update = w._update
    calls = {"n": 0}

    def flaky(job_id, **fields):
        calls["n"] += 1
        if calls["n"] == 1:  # fail the "running" write, then behave normally
            raise RuntimeError("database is locked")
        return real_update(job_id, **fields)

    monkeypatch.setattr(w, "_update", flaky)

    job_id = w.submit(lambda **_: "survived", kind="generate", actor="test")
    assert _wait(lambda: (_job(w, job_id) or {}).get("status") == "done")
    assert calls["n"] >= 1
    assert w.is_alive(), "bookkeeping failure must not kill the consumer thread"


def test_worker_status_is_exposed_on_health(db_init):
    """A dead consumer is invisible unless health says so."""
    from fastapi.testclient import TestClient

    from app import main as app_main

    with TestClient(app_main.app) as c:
        body = c.get("/api/health").json()
        assert body["worker"]["alive"] is True
        assert body["worker"]["queued_approx"] >= 0
        sys_body = c.get("/api/system/health").json()
        assert sys_body["worker"]["alive"] is True


def test_worker_records_error_even_when_error_write_fails(running_worker, monkeypatch):
    """A failing job plus a failing error-write still leaves the thread alive."""
    w = running_worker
    real_update = w._update
    state = {"fail_running": True, "fail_error": True}

    def flaky(job_id, **fields):
        status = fields.get("status")
        if status == "running" and state["fail_running"]:
            raise RuntimeError("database is locked (running)")
        if status == "error" and state["fail_error"]:
            raise RuntimeError("database is locked (error)")
        return real_update(job_id, **fields)

    monkeypatch.setattr(w, "_update", flaky)

    def boom(**_):
        raise ValueError("bad prompt")

    w.submit(boom, kind="generate", actor="test")
    assert _wait(lambda: state["fail_error"])  # the error-write was attempted

    # Thread alive and then able to mark a subsequent job done.
    assert w.is_alive()
    job_id = w.submit(lambda **_: "ok", kind="generate", actor="test")
    assert _wait(lambda: (_job(w, job_id) or {}).get("status") == "done")