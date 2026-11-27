"""Per-account Instagram credentials: encrypted at rest, strict 1:1, live toggle, revoke persists.

The revoke path matters most — a token that reports "revoked" but is still returned by
``get_token`` is not revoked. These tests run against the real SQLite schema (no mocks).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.models import AccountCredential
from app.services import credentials as cred_svc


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


def _cred(session: Session, persona_id: str) -> AccountCredential | None:
    return session.exec(
        select(AccountCredential).where(AccountCredential.persona_id == persona_id)
    ).first()


def test_store_encrypts_at_rest_and_roundtrips(persona):
    with Session(get_engine()) as s:
        cred_svc.store(s, persona.id, "17841400000000000", "SECRET-TOKEN", actor="user")
        s.commit()
        stored = _cred(s, persona.id)
        assert stored is not None
        assert stored.token_ciphertext != b"SECRET-TOKEN"
        assert b"SECRET-TOKEN" not in stored.token_ciphertext
        assert stored.dry_run_only is True          # dry-run is the default
        assert cred_svc.get_token(s, persona.id) == "SECRET-TOKEN"


def test_strict_one_to_one(persona):
    with Session(get_engine()) as s:
        cred_svc.store(s, persona.id, "1", "T1")
        s.commit()
        with pytest.raises(cred_svc.CredentialError):
            cred_svc.store(s, persona.id, "2", "T2")


def test_live_toggle(persona):
    with Session(get_engine()) as s:
        cred_svc.store(s, persona.id, "1", "T1")
        s.commit()
        cred_svc.set_live(s, persona.id, True)
        s.commit()
        assert _cred(s, persona.id).dry_run_only is False
        cred_svc.set_live(s, persona.id, False)
        s.commit()
        assert _cred(s, persona.id).dry_run_only is True


def test_revoke_persists_and_blocks_the_token(persona):
    with Session(get_engine()) as s:
        cred_svc.store(s, persona.id, "1", "T1")
        s.commit()
        cred = cred_svc.revoke(s, persona.id)
        s.commit()
        assert cred.revoked_at is not None
        assert _cred(s, persona.id).revoked_at is not None
        with pytest.raises(cred_svc.CredentialError):
            cred_svc.get_token(s, persona.id)


def test_revoke_endpoint_actually_commits(client, persona):
    """Regression: the route used to set revoked_at without committing, so the token stayed live."""
    with Session(get_engine()) as s:
        cred_svc.store(s, persona.id, "1", "T1")
        s.commit()
    r = client.post(f"/api/accounts/{persona.slug}/revoke", json={"confirm": True})
    assert r.status_code == 200, r.text
    with Session(get_engine()) as s:
        assert _cred(s, persona.id).revoked_at is not None
        with pytest.raises(cred_svc.CredentialError):
            cred_svc.get_token(s, persona.id)


def test_store_endpoint_defaults_to_dry_run(client, persona):
    r = client.post(f"/api/accounts/{persona.slug}/credentials",
                    json={"ig_user_id": "17841400000000000", "token": "T"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["dry_run_only"] is True
    with Session(get_engine()) as s:
        assert _cred(s, persona.id).dry_run_only is True
