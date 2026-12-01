"""Tests for the management API (routes.py): mount, personas, activity, guidance, credentials.

These run against the real SQLite schema through the app's TestClient. The previous versions
mocked ``Session`` and asserted on MagicMock plumbing, so they failed without testing anything.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.audit import append_audit
from app.db import get_engine
from app.models import AccountCredential, AuditLog, ContentItem, Persona
from fastapi.testclient import TestClient
from sqlmodel import Session, select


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


def test_05b_group_rules_collapses_duplicates():
    from app.services.coach import _group_rules

    rules = [
        {"level": "warn", "scope": "zoya", "title": "Approval pending",
         "detail": "pending for 50.0h", "action": {"label": "Review", "kind": "review"}},
        {"level": "warn", "scope": "zoya", "title": "Approval pending",
         "detail": "pending for 48.0h", "action": {"label": "Review", "kind": "review"}},
        {"level": "info", "scope": "global", "title": "Scheduler not running",
         "detail": "not active", "action": {"label": "Check", "kind": "startup"}},
    ]
    out = _group_rules(rules)
    assert len(out) == 2, out
    grouped = next(r for r in out if r["title"].startswith("Approval pending"))
    assert grouped["count"] == 2
    assert grouped["title"] == "Approval pending ×2"
    assert "2 items" in grouped["detail"]
    assert "pending for 50.0h" in grouped["detail"]  # oldest kept
    assert grouped["action"]["label"] == "Review"  # first action target kept
    # A unique rule is passed through without a count.
    unique = next(r for r in out if r["title"] == "Scheduler not running")
    assert "count" not in unique


def test_06_revoke_credential_endpoint_persists(client, persona):
    from app.services import credentials as cred_svc

    with Session(get_engine()) as s:
        cred_svc.store(s, persona.id, "17841400000000000", "TOKEN")
        s.commit()
    r = client.post(f"/api/accounts/{persona.slug}/revoke", json={"confirm": True})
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


# ---------------------------------------------------------------------------
# ST-19: account management payloads and audit evidence.
# The UI tests (frontend/src/Management.test.jsx) render the same data to assert
# that no token value can reach the DOM. Here we assert the API side.
# ---------------------------------------------------------------------------
SECRET = "SUPER_SECRET_TOKEN_VALUE"


def _store(client, persona, *, live=False):
    r = client.post(f"/api/accounts/{persona.slug}/credentials", json={
        "ig_user_id": "17841400000000000",
        "token": SECRET,
        "dry_run_only": not live,
    })
    assert r.status_code == 200, r.text
    return r.json()


def test_08_accounts_list_has_no_secret_and_reports_real_state(client, persona):
    _store(client, persona)
    data = client.get("/api/accounts").json()
    # The fixture seeds three personas; each must get a card, but only this one has a credential.
    assert len(data) == 3
    row = next(r for r in data if r["persona_slug"] == persona.slug)
    assert all(not r["has_credential"] for r in data if r["persona_slug"] != persona.slug)
    assert row["persona_name"] == persona.display_name
    assert row["persona_handle"] == persona.account_handle
    assert row["ig_user_id"] == "1784…0000"  # masked, never the raw credential payload
    assert row["live"] is False and row["connected"] is True
    assert "instagram_content_publish" in row["scopes"]
    assert row["scope_mask"] == "instagram_basic (+1)"
    assert row["has_credential"] is True and row["revoked"] is False
    assert row["token_age_days"] == 0
    assert all("token" not in r and "token_ciphertext" not in r for r in data)
    assert SECRET not in json.dumps(data)


def test_live_mode_requires_credential_and_prior_verify(client, persona):
    """Live mode must not be one click away on an unverified or missing credential."""
    blocked = client.post(f"/api/accounts/{persona.slug}/live", json={"live": True})
    assert blocked.status_code == 400
    assert "no credential" in blocked.json()["detail"]

    _store(client, persona)
    blocked = client.post(f"/api/accounts/{persona.slug}/live", json={"live": True})
    assert blocked.status_code == 400
    assert "verify this credential" in blocked.json()["detail"]

    client.post(f"/api/accounts/{persona.slug}/verify", params={"dry_run": True})
    assert client.post(f"/api/accounts/{persona.slug}/live", json={"live": True}).json()["live"] is True


def test_09_dry_run_verify_and_mode_toggle_reflect_in_state(client, persona):
    _store(client, persona)
    dry = client.post(f"/api/accounts/{persona.slug}/verify", params={"dry_run": True})
    assert dry.status_code == 200, dry.text
    assert dry.json()["mode"] == "dry_run"
    assert dry.json()["result"] == "dry-run: no live API call"
    assert SECRET not in json.dumps(dry.json())

    # A second dry-run verify is safe and adds another audit row; the card shows the latest.
    again = client.post(f"/api/accounts/{persona.slug}/verify", params={"dry_run": True})
    assert again.status_code == 200, again.text
    row = next(r for r in client.get("/api/accounts").json() if r["persona_slug"] == persona.slug)
    assert row["last_verify_result"] == "dry-run: no live API call"
    assert row["last_verify_at"]

    assert client.post(f"/api/accounts/{persona.slug}/live", json={"live": True}).json()["live"] is True
    row = next(r for r in client.get("/api/accounts").json() if r["persona_slug"] == persona.slug)
    assert row["live"] is True and row["dry_run_only"] is False
    assert client.post(f"/api/accounts/{persona.slug}/live", json={"live": False}).json()["live"] is False

    with Session(get_engine()) as s:
        for action in ("credential_store", "credential_verify", "credential_live_toggle"):
            logs = s.exec(select(AuditLog).where(AuditLog.action == action)).all()
            assert logs, f"missing audit action {action}"
            assert all(row.actor == "user" for row in logs)
            assert all(SECRET not in json.dumps(row.detail) for row in logs)
        verify_logs = s.exec(select(AuditLog).where(AuditLog.action == "credential_verify")).all()
        assert len(verify_logs) == 2
        assert all(row.detail.get("result") == "dry-run: no live API call" for row in verify_logs)
        assert all(row.detail.get("mode") == "dry_run" for row in verify_logs)


def test_10_credential_errors_are_unchanged_and_no_token_leaks(client, persona):
    missing = client.post(f"/api/accounts/{persona.slug}/verify", params={"dry_run": True})
    assert missing.status_code == 400
    assert missing.json()["detail"] == "no credential for persona"
    _store(client, persona)
    client.post(f"/api/accounts/{persona.slug}/revoke", json={"confirm": True})
    revoked = client.post(f"/api/accounts/{persona.slug}/verify", params={"dry_run": True})
    assert revoked.status_code == 400
    assert revoked.json()["detail"] == "credential revoked"
    assert SECRET not in json.dumps(revoked.json())


def test_11_revoke_requires_explicit_confirmation(client, persona):
    _store(client, persona)
    unconfirmed = client.post(f"/api/accounts/{persona.slug}/revoke", json={"confirm": False})
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["detail"] == "revoke requires explicit confirmation"
    before = next(r for r in client.get("/api/accounts").json() if r["persona_slug"] == persona.slug)
    assert before["revoked"] is False

    confirmed = client.post(f"/api/accounts/{persona.slug}/revoke", json={"confirm": True})
    assert confirmed.status_code == 200 and confirmed.json()["revoked"] is True
    row = next(r for r in client.get("/api/accounts").json() if r["persona_slug"] == persona.slug)
    assert row["revoked"] is True and row["connected"] is False
    with Session(get_engine()) as s:
        log = s.exec(select(AuditLog).where(AuditLog.action == "credential_revoke")).first()
        assert log is not None and log.actor == "user"
        assert SECRET not in json.dumps(log.detail)


def test_12_publish_history_is_per_persona_and_has_no_secret(client, persona):
    from app.services.publisher import build_graph_payload

    _store(client, persona)
    with Session(get_engine()) as s:
        other = _make_persona(s, "history-other", "Other")
        s.commit()
        own = ContentItem(persona_id=persona.id, kind="caption", status="published",
                          caption="mine", payload_path="assets/p.png", disclosure=True)
        theirs = ContentItem(persona_id=other.id, kind="caption", status="published",
                             caption="secret-other", payload_path="assets/q.png", disclosure=True)
        s.add_all([own, theirs])
        s.flush()
        for item, ts in ((own, "2026-01-01T00:00:00Z"), (theirs, "2026-01-02T00:00:00Z")):
            append_audit(s, actor="user", action="dryrun_publish", subject_type="content_item",
                         subject_id=item.id, detail={"mode": "dry_run", "sent": False,
                                                    "preview": build_graph_payload(item, persona if item == own else other),
                                                    "ts": ts})
        s.commit()

    r = client.get(f"/api/accounts/{persona.slug}/publish-history?limit=50")
    assert r.status_code == 200, r.text
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["persona"] == persona.slug and rows[0]["sent"] is False
    assert rows[0]["mode"] == "dry_run" and rows[0]["status"] == "published"
    assert "secret-other" not in json.dumps(rows)
    assert SECRET not in json.dumps(rows)
    assert client.get("/api/accounts/no-such-persona/publish-history").json() == []


def test_13_account_ui_never_renders_credentials_and_confirms_revoke():
    """The account card's rendered text is built only from non-secret account fields."""
    source = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "Management.jsx").read_text(encoding="utf-8")
    # No token value, ciphertext or raw payload is interpolated into JSX text.
    for forbidden in ("{row.token}", "{r.token}", "token_ciphertext", ".ciphertext"):
        assert forbidden not in source
    # The form clears the secret immediately after storing it.
    assert 'setForm({ ig_user_id: "", token: "", dry_run_only: true })' in source
    # Destructive/mode actions go through an explicit confirmation dialog.
    assert 'role="alertdialog"' in source
    assert "Confirm revoke" in source
    assert "Confirm mode change" in source
    assert 'body: JSON.stringify({ confirm: true })' in source
