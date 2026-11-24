"""Tests for the management API (routes.py): mount, personas, activity, guidance, credentials.

These run against the real SQLite schema through the app's TestClient. The previous versions
mocked ``Session`` and asserted on MagicMock plumbing, so they failed without testing anything.
"""

from __future__ import annotations

import pytest

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.models import AccountCredential, AuditLog, ContentItem, Persona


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


def _make_persona(session: Session, slug: str, name: str) -> Persona:
    p = Persona(id=f"id-{slug}", slug=slug, display_name=name, account_handle=f"@{slug}",
                status="active", bio="", disclosure_line="AI disclosure")
    session.add(p)
    return p


def test_01_mount_presence():
    """All management routes the dashboard depends on are registered under /api."""
    from app.api import management as routes

    assert routes.router.prefix == "/api"
    paths = {r.path for r in routes.router.routes}
    expected = {
        "/api/personas/{slug}/detail", "/api/personas/{slug}", "/api/accounts",
        "/api/accounts/{slug}/credentials", "/api/accounts/{slug}/live",
        "/api/accounts/{slug}/verify", "/api/accounts/{slug}/revoke",
        "/api/activity", "/api/guidance", "/api/playbook",
    }
    missing = expected - paths
    assert not missing, f"missing routes: {missing}"


def test_02_persona_detail_by_slug(client, persona):
    """persona_detail must look up by slug, not by primary key (the PK is a UUID)."""
    r = client.get(f"/api/personas/{persona.slug}/detail")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["slug"] == persona.slug
    assert data["display_name"] == persona.display_name
    assert "drafts_count" in data and "credential_exists" in data


def test_02b_persona_detail_404_for_unknown_slug(client):
    assert client.get("/api/personas/no-such-persona/detail").status_code == 404


def _new_persona_payload(slug="test-create"):
    return {
        "slug": slug,
        "display_name": "Test Create",
        "account_handle": "@test_create",
        "disclosure_line": "I am an AI-generated character.",
        "bio": "Hello. I am an AI-generated character. Always disclosed.",
    }


def test_02c_create_persona_ok_and_audited(client):
    """ST-14: create persists a persona, serves GET /{slug}, and records persona_create."""
    r = client.post("/api/personas", json=_new_persona_payload())
    assert r.status_code == 200, r.text
    assert r.json()["slug"] == "test-create"

    detail = client.get("/api/personas/test-create")
    assert detail.status_code == 200, detail.text
    assert detail.json()["display_name"] == "Test Create"

    with Session(get_engine()) as s:
        rows = s.exec(select(AuditLog).where(AuditLog.action == "persona_create")).all()
        assert any(row.subject_type == "persona" for row in rows)
        from app.audit import verify_chain
        ok, _, bad = verify_chain(s)
        assert ok, f"audit chain broken at {bad}"


def test_02d_create_persona_rejects_duplicate_slug(client):
    assert client.post("/api/personas", json=_new_persona_payload()).status_code == 200
    duplicate = client.post("/api/personas", json=_new_persona_payload())
    assert duplicate.status_code == 409, duplicate.text


def test_02e_create_persona_rejects_missing_disclosure(client):
    """H3: a bio without its disclosure line is refused before any row is written."""
    payload = _new_persona_payload("no-disclosure")
    payload["bio"] = "A character with no disclosure sentence."
    r = client.post("/api/personas", json=payload)
    assert r.status_code in (400, 422), r.text
    with Session(get_engine()) as s:
        assert not s.exec(select(Persona).where(Persona.slug == "no-disclosure")).first()


def test_03_update_persona_by_slug(client, persona):
    r = client.patch(f"/api/personas/{persona.slug}",
                     json={"display_name": "Renamed Persona", "status": "paused"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["display_name"] == "Renamed Persona"
    assert body["status"] == "paused"
    with Session(get_engine()) as s:
        assert s.get(Persona, persona.id).status == "paused"


def test_03b_bio_must_contain_the_disclosure_line(client, persona):
    r = client.patch(f"/api/personas/{persona.slug}",
                     json={"bio": "no disclosure here", "disclosure_line": "REQUIRED LINE"})
    assert r.status_code == 400


def test_04_activity_attribution_is_per_subject(persona):
    """Activity rows resolve the persona that owns the subject, not one fixed persona."""
    from app.services.activity import activity as get_activity

    with Session(get_engine()) as s:
        other = _make_persona(s, "other-persona", "Other")
        s.commit()
        mine = ContentItem(persona_id=persona.id, kind="caption", status="draft", caption="mine")
        theirs = ContentItem(persona_id=other.id, kind="caption", status="draft", caption="theirs")
        s.add_all([mine, theirs])
        s.flush()
        s.add_all([
            AuditLog(actor="system", action="generate", subject_type="content_item",
                     subject_id=mine.id, payload_hash="a", row_hash="r1"),
            AuditLog(actor="system", action="generate", subject_type="content_item",
                     subject_id=theirs.id, payload_hash="b", row_hash="r2"),
        ])
        s.commit()

        rows = get_activity(s, 50, None)
        by_prefix = {r["subject_id"]: r["persona"] for r in rows if r["subject_id"]}
        assert by_prefix[mine.id[:16] + "..."] == persona.slug
        assert by_prefix[theirs.id[:16] + "..."] == "other-persona"


def test_05_guidance_returns_without_raising(persona):
    from app.services.coach import guidance

    with Session(get_engine()) as s:
        result = guidance(s)
    assert isinstance(result, list)


def test_06_revoke_credential_endpoint_persists(client, persona):
    from app.services import credentials as cred_svc

    with Session(get_engine()) as s:
        cred_svc.store(s, persona.id, "17841400000000000", "TOKEN")
        s.commit()
    r = client.post(f"/api/accounts/{persona.slug}/revoke")
    assert r.status_code == 200, r.text
    assert r.json()["revoked"] is True
    with Session(get_engine()) as s:
        cred = s.exec(
            select(AccountCredential).where(AccountCredential.persona_id == persona.id)
        ).first()
        assert cred.revoked_at is not None
        with pytest.raises(cred_svc.CredentialError):
            cred_svc.get_token(s, persona.id)


def test_07_activity_honours_persona_slug_filter(persona):
    from app.services.activity import activity as get_activity

    with Session(get_engine()) as s:
        item = ContentItem(persona_id=persona.id, kind="caption", status="draft", caption="filtered")
        s.add(item)
        s.flush()
        s.add(AuditLog(actor="system", action="generate", subject_type="content_item",
                       subject_id=item.id, payload_hash="a", row_hash="r1"))
        s.commit()

        mine = get_activity(s, 50, persona.slug)
        assert any(r["persona"] == persona.slug and r["subject_id"].startswith(item.id[:16])
                   for r in mine)
        # an unknown slug attributes nothing rather than guessing a persona
        assert all(r["persona"] is None for r in get_activity(s, 50, "no-such-persona"))
