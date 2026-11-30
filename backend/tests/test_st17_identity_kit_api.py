"""ST-17: identity-kit matrix runner endpoint checks (regression for session.app bug)."""

import pytest
from app.config import get_settings
from app.models import AuditLog, IdentityKit, Persona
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


def _kit_with_views(two_views=True):
    from app.db import get_engine

    with Session(get_engine()) as s:
        persona = s.exec(select(Persona)).first()
        assert persona is not None
        kit = IdentityKit(
            persona_id=persona.id,
            version=1,
            canonical_refs={"views": ["front.png", "side.png"] if two_views else []},
            status="active",
        )
        s.add(kit)
        s.commit()
        s.refresh(kit)
        return kit.id, persona.slug


def test_identity_kits_report_verified_matrix(client, monkeypatch):
    """The viewer must see whether a kit has a certified identity matrix."""
    from app.api import management
    monkeypatch.setattr(management, "read_matrix_summary", lambda slug, **_: {
        "status": "ok", "shots": 12, "passed": 12,
        "matrix_pass": True, "embedder": "insightface-buffalo_l",
    })
    _kit_with_views()
    response = client.get("/api/identity-kits")
    assert response.status_code == 200
    kit = response.json()[0]
    assert kit["matrix"]["matrix_pass"] is True
    assert kit["matrix"]["shots"] == 12


def test_unknown_kit_returns_404(client):
    assert client.post("/api/identity-kits/does-not-exist/run").status_code == 404


def test_global_kill_switch_refuses_matrix(client, monkeypatch):
    kit_id, _ = _kit_with_views()
    monkeypatch.setattr(get_settings(), "global_kill_switch", True)
    r = client.post(f"/api/identity-kits/{kit_id}/run")
    assert r.status_code == 403
    assert "kill switch" in r.json()["detail"].lower()


def test_matrix_enqueues_one_job_per_view_and_audits(client, monkeypatch):
    kit_id, slug = _kit_with_views()
    submitted = []

    def fake_submit(fn, **kwargs):
        submitted.append((fn, kwargs))
        return f"job-{len(submitted)}"

    monkeypatch.setattr(client.app.state.worker, "submit", fake_submit)
    r = client.post(f"/api/identity-kits/{kit_id}/run")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "queued"
    assert body["view_count"] == 2
    assert body["job_count"] == 2
    assert body["job_ids"] == ["job-1", "job-2"]
    assert [call[1]["view_path"] for call in submitted] == ["front.png", "side.png"]
    assert all(call[1]["persona_slug"] == slug for call in submitted)

    from app.db import get_engine
    with Session(get_engine()) as s:
        rows = s.exec(select(AuditLog).where(AuditLog.action == "identity_kit_matrix_run")).all()
        assert any(row.subject_id == kit_id for row in rows)
