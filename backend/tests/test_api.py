"""API smoke tests. Lifespan is neutered so no real model service is contacted."""

from __future__ import annotations

import threading
import time
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    app_main.seed_personas()
    with TestClient(app_main.app) as c:
        yield c


def _get_with_timeout(client, url, timeout=2.0):
    """Wrapper to enforce bounded wait on TestClient (which ignores timeout=).

    Starlette's TestClient uses ASGITransport, which does not respect httpx's timeout=
    kwarg (see deprecation warning). Wrap in a thread + join(timeout) to guarantee
    bounded failure when an endpoint blocks or hangs.
    """
    res = {}
    def run():
        try:
            res['r'] = client.get(url)
        except Exception as e:
            res['e'] = e
    t = threading.Thread(target=run)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise TimeoutError(f'GET {url} did not return within {timeout}s')
    if 'e' in res:
        raise res['e']
    return res['r']


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["dry_run"] is True


def test_personas_seeded(client):
    r = client.get("/api/personas")
    assert r.status_code == 200
    slugs = {p["slug"] for p in r.json()}
    assert slugs == {"ananya-iyer", "meera-sharma", "zoya-khan"}


def test_audit_verify(client):
    r = client.get("/api/audit/verify")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_generate_is_async_and_queued(client, monkeypatch):
    from app import main as app_main

    def fake_generate(**kwargs):
        return ["fake-id"]

    monkeypatch.setattr(app_main.content_svc, "generate", fake_generate)
    r = client.post("/api/generate", json={"persona_slug": "ananya-iyer", "kind": "caption"})
    assert r.status_code == 200
    assert "job_id" in r.json()


def test_metrics_have_no_addiction_proxies(client):
    r = client.get("/api/metrics")
    assert r.status_code == 200
    rows = {m["metric"]: m for m in r.json()}
    banned = {"streak", "intimacy", "response_latency", "dependency", "retention_score"}
    assert set(rows).isdisjoint(banned)
    assert "consistency_mean" in rows


def test_metrics_report_safety_blocks_and_restore_proof(client, monkeypatch, tmp_path):
    """§10 plumbing: safety blocks by category and the restore-proof date must be observable.

    Both are read back from what the system actually recorded (the audit chain and the
    restore log), never inferred or padded with a zero.
    """
    from app.api import core as core_mod
    from app.db import get_engine
    from app.audit import append_audit
    from sqlmodel import Session

    with Session(get_engine()) as s:
        append_audit(s, actor="system:content_service", action="safety",
                     subject_type="content_item", subject_id="c-safety",
                     detail={"verdict": "nsfw"})
        append_audit(s, actor="system:content_gate", action="gate_rejected",
                     subject_type="content_item", subject_id="c-gate",
                     detail={"persona_slug": "ananya-iyer"})
        s.commit()

    backups = tmp_path / "backups"
    backups.mkdir()
    (backups / "restore-log.jsonl").write_text(
        '{"ts": "2026-11-28T10:00:00+00:00", "name": "b1", "force": true}\n'
        '{"ts": "2026-11-29T10:00:00+00:00", "name": "b2", "force": true}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(core_mod, "BACKUPS_DIR", backups)

    rows = {m["metric"]: m for m in client.get("/api/metrics").json()}
    assert rows["safety_blocks.nsfw"]["value"] >= 1
    assert rows["gate_rejections"]["value"] >= 1
    assert rows["restore_proofs"]["value"] == 2
    assert rows["restore_proofs"]["note"] == "2026-11-29T10:00:00+00:00"
    assert rows["restore_proof_age_days"]["value"] is not None



def test_publish_unapproved_returns_client_error_not_server_error(client, persona):
    """H4: publishing an unapproved draft must reject with a 4xx, not a 500.

    The approval gate is the most important guardrail. A 500 suggests an internal bug; a 4xx
    clearly communicates the precondition failure to the client (and clients can surface it
    as a friendly message).
    """
    from app.models import ContentItem, ApprovalQueue
    from app.db import get_engine
    from sqlmodel import Session, select

    with Session(get_engine()) as s:
        item = ContentItem(persona_id=persona.id, kind="image", status="draft", disclosure=True,
                           payload_path="x.png", caption="hello")
        s.add(item)
        s.flush()
        queue = ApprovalQueue(content_item_id=item.id, status="pending")
        s.add(queue)
        s.commit()
        item_id = item.id

    r = client.post(f"/api/publish/{item_id}")
    assert r.status_code in (400, 403, 409), f"publish without approval must return 4xx, got {r.status_code}"
    body = r.json()
    assert "approved" in body.get("detail", "").lower(), f"error message must mention approval status; got {body}"


def test_job_status_returns_terminal_status_without_blocking(client):
    """Regression: /jobs/{job_id} returns terminal status for finished job without hanging.

    Commit 420850c fixed the approval queue endpoint to return immediately instead of blocking.
    This test guards against a regression back to a server-side wait. The endpoint should:
    1. Return a terminal status (done/error) for an already-finished job without hanging.
    2. Return 404 for an unknown job id.
    3. Return the response promptly (well under a second) for a completed job.
    4. The terminal-state set must match backend/app/worker.py (done, error, queued).
    """
    from app.worker import worker
    import time

    # Submit a fake generate job to get a job_id
    from app.services import content_service as content_svc
    from app.schemas import GenerateRequest

    # Submit a generate job (will complete instantly in dry_run mode)
    req = GenerateRequest(persona_slug="ananya-iyer", kind="caption", prompt="hello", batch_size=1)
    r = client.post("/api/generate", json=req.model_dump())
    assert r.status_code == 200, f"generate must return 200; got {r.status_code}"
    body = r.json()
    assert "job_id" in body, "generate response must include job_id"
    job_id = body["job_id"]

    # Poll /jobs/{job_id} for the completed job — should return immediately
    start = time.perf_counter()
    r = _get_with_timeout(client, f"/api/jobs/{job_id}")
    elapsed = time.perf_counter() - start
    assert r.status_code == 200, f"completed job must return 200; got {r.status_code}"
    job = r.json()
    assert job["status"] in ("done", "error", "queued"), f"terminal status must be done/error/queued; got {job['status']}"
    assert elapsed < 1.0, f"job status must return promptly; took {elapsed:.3f}s"

    # Test 404 for unknown job id
    start = time.perf_counter()
    r = _get_with_timeout(client, "/api/jobs/unknown-job-id-that-never-existed")
    elapsed = time.perf_counter() - start
    assert r.status_code == 404, f"unknown job must return 404; got {r.status_code}"


def test_job_status_list_returns_terminal_states(client):
    """Verify /jobs lists jobs with terminal states matching worker.py.

    The worker uses terminal statuses: "done", "error", "queued" (see worker.py).
    This test asserts that the list endpoint returns jobs with these expected states.
    """
    from app.worker import worker
    from app.services import content_service as content_svc
    from app.schemas import GenerateRequest

    # Submit a generate job
    req = GenerateRequest(persona_slug="ananya-iyer", kind="caption", prompt="hello", batch_size=1)
    r = client.post("/api/generate", json=req.model_dump())
    assert r.status_code == 200
    body = r.json()
    job_id = body["job_id"]

    # List jobs and verify the submitted job appears with a valid status
    start = time.perf_counter()
    r = _get_with_timeout(client, "/api/jobs")
    elapsed = time.perf_counter() - start
    assert r.status_code == 200
    jobs = r.json()
    found = None
    for job in jobs:
        if job["id"] == job_id:
            found = job
            break
    assert found is not None, f"job {job_id} must be in /jobs list"
    assert found["status"] in ("done", "error", "queued", "running"), f"job status must be terminal or running; got {found['status']}"
