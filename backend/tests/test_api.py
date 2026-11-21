"""API smoke tests. Lifespan is neutered so no real model service is contacted."""

from __future__ import annotations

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


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["dry_run"] is True


def test_personas_seeded(client):
    r = client.get("/personas")
    assert r.status_code == 200
    slugs = {p["slug"] for p in r.json()}
    assert slugs == {"ananya-iyer", "meera-sharma", "zoya-khan"}


def test_audit_verify(client):
    r = client.get("/audit/verify")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_generate_is_async_and_queued(client, monkeypatch):
    from app import main as app_main

    def fake_generate(**kwargs):
        return ["fake-id"]

    monkeypatch.setattr(app_main.content_svc, "generate", fake_generate)
    r = client.post("/generate", json={"persona_slug": "ananya-iyer", "kind": "caption"})
    assert r.status_code == 200
    assert "job_id" in r.json()


def test_metrics_have_no_addiction_proxies(client):
    r = client.get("/metrics")
    assert r.status_code == 200
    names = {m["metric"] for m in r.json()}
    banned = {"streak", "intimacy", "response_latency", "dependency", "retention_score"}
    assert names.isdisjoint(banned)
    assert "consistency_mean" in names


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

    r = client.post(f"/publish/{item_id}")
    assert r.status_code in (400, 403, 409), f"publish without approval must return 4xx, got {r.status_code}"
    body = r.json()
    assert "approved" in body.get("detail", "").lower(), f"error message must mention approval status; got {body}"
