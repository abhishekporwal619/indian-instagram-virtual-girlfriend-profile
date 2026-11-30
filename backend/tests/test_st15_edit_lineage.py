"""ST-15 acceptance: queue review drawer caption edits + edit lineage.

End-to-end at the API boundary: an edit must create a NEW version row (never
mutating the original), the new version must be enqueued and approvable, and a
superseded version must be refused. Also pins the identity-consistency fallback
contract from the 2026-11-25 audit note (docs/CONSISTENCY_RUBRIC.md section 5).
"""

from __future__ import annotations

import os

import pytest
from app.db import get_engine
from app.models import ApprovalQueue, AuditLog, ContentItem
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


def _queued_draft(persona, caption="original caption"):
    with Session(get_engine()) as s:
        item = ContentItem(persona_id=persona.id, kind="caption", status="draft",
                           disclosure=True, caption=caption, detail={})
        s.add(item)
        s.flush()
        queue = ApprovalQueue(content_item_id=item.id, status="pending")
        s.add(queue)
        s.commit()
        return item.id


def test_edit_creates_new_version_and_lineage_keeps_original(client, persona):
    """Editing a caption keeps the old version readable via lineage."""
    original_id = _queued_draft(persona)

    r = client.post(f"/api/content/{original_id}/edit", json={"caption": "edited caption"})
    assert r.status_code == 200, r.text
    edited = r.json()
    assert edited["id"] != original_id
    assert edited["status"] == "draft"
    assert edited["caption"] == "edited caption"
    assert edited["edited_from_id"] == original_id
    assert edited["edit_count"] == 1

    with Session(get_engine()) as s:
        original = s.get(ContentItem, original_id)
        new = s.get(ContentItem, edited["id"])
        assert original.caption == "original caption"  # original never mutated
        assert original.edit_count == 0
        assert new.edited_from_id == original.id
        assert s.exec(select(ApprovalQueue).where(
            ApprovalQueue.content_item_id == new.id,
            ApprovalQueue.status == "pending")).first() is not None

    for requested in (original_id, edited["id"]):
        lineage = client.get(f"/api/content/{requested}/lineage")
        assert lineage.status_code == 200, lineage.text
        data = lineage.json()
        assert data["original"]["id"] == original_id
        assert data["original"]["caption"] == "original caption"
        assert data["versions"][0]["id"] == edited["id"]
        assert data["versions"][0]["caption"] == "edited caption"
        assert data["edit_count"] == 1
        assert data["requested_id"] == requested


def test_superseded_version_cannot_be_approved_but_new_version_can(client, persona):
    """Approve acts on the selected version id; a superseded id is refused."""
    original_id = _queued_draft(persona)
    edit = client.post(f"/api/content/{original_id}/edit", json={"caption": "v2"})
    assert edit.status_code == 200, edit.text
    new_id = edit.json()["id"]

    refused = client.post("/api/approve", json={"content_item_id": original_id,
                                                "decision": "approve"})
    assert refused.status_code == 400
    assert "superseded" in refused.json()["detail"]

    approved = client.post("/api/approve", json={"content_item_id": new_id,
                                                 "decision": "approve"})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    with Session(get_engine()) as s:
        assert s.get(ContentItem, original_id).status == "draft"  # old version untouched
        assert s.get(ContentItem, new_id).status == "approved"
        audit_rows = s.exec(select(AuditLog)).all()
        audit_actions = {row.action for row in audit_rows}
        assert {"content_edit", "approve"} <= audit_actions
        edit_audit = next(row for row in audit_rows if row.action == "content_edit")
        assert "queue_id" in (edit_audit.detail or {})  # new version is enqueued + audited
    assert client.get("/api/audit/verify").json()["ok"] is True


def test_edit_unknown_content_is_not_found(client):
    r = client.post("/api/content/does-not-exist/edit", json={"caption": "x"})
    assert r.status_code == 404
    assert client.get("/api/content/does-not-exist/lineage").status_code == 404


def test_identity_fallback_is_opt_in_and_labelled(monkeypatch, studio_env):
    """Explicit pass/fail check for docs/CONSISTENCY_RUBRIC.md section 5.

    FAIL condition: get_embedder() silently substitutes the pHash scorer when
    InsightFace is unavailable. PASS: it fails closed unless the flag is set,
    and the opted-in scorer identifies itself as the labelled fallback.
    """
    from app.config import reload_settings
    from app.services.consistency import EmbeddingError, HashEmbedder, get_embedder

    assert not (studio_env / "models" / "insightface").exists()

    previous = os.environ.get("STUDIO_ALLOW_HASH_EMBEDDER")
    monkeypatch.delenv("STUDIO_ALLOW_HASH_EMBEDDER", raising=False)
    reload_settings()
    try:
        with pytest.raises(EmbeddingError, match="ALLOW_HASH_EMBEDDER"):
            get_embedder()
    finally:
        if previous is not None:
            monkeypatch.setenv("STUDIO_ALLOW_HASH_EMBEDDER", previous)
        reload_settings()

    monkeypatch.setenv("STUDIO_ALLOW_HASH_EMBEDDER", "1")
    reload_settings()
    try:
        embedder = get_embedder()
        assert isinstance(embedder, HashEmbedder)
        assert embedder.name == "phash-fallback"  # labelled, never a silent substitution
    finally:
        if previous is None:
            monkeypatch.delenv("STUDIO_ALLOW_HASH_EMBEDDER", raising=False)
        else:
            monkeypatch.setenv("STUDIO_ALLOW_HASH_EMBEDDER", previous)
        reload_settings()
