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
