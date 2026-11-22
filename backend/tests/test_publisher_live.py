"""Publisher: local-only Graph payload shape and the H4 approval gate.

Hermetic: uses the shared conftest DB fixtures, no network and no real tokens.
"""

from __future__ import annotations

import pytest
from sqlmodel import Session

from app.db import get_engine
from app.models import AccountCredential, ApprovalQueue, ContentItem
from app.services import approval as approval_svc
from app.services import publisher as publisher_svc


def _draft(s: Session, persona_id: str):
    item = ContentItem(persona_id=persona_id, kind="image", status="draft",
                       disclosure=True, payload_path="test.jpg", caption="Test caption")
    s.add(item)
    s.flush()
    s.add(ApprovalQueue(content_item_id=item.id, status="pending"))
    s.flush()
    return item


def _credential(s: Session, persona_id: str):
    s.add(AccountCredential(persona_id=persona_id, ig_user_id="ig_123",
                            token_ciphertext=b"x", dry_run_only=True))
    s.flush()


def test_build_graph_payload_uses_local_asset_and_disclosure(persona):
    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        s.commit()
        payload = publisher_svc.build_graph_payload(item, persona)
    assert payload["image_url"] == "http://127.0.0.1:8000/assets/test.jpg"
    assert payload["disclosure"] is True
    assert persona.disclosure_line in payload["caption"]


def test_publish_unapproved_is_blocked(persona):
    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        _credential(s, persona.id)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        with pytest.raises(publisher_svc.PublishError, match="approved"):
            publisher_svc.publish(s, item_id, actor="user")


def test_publish_after_approval_is_dry_run(persona):
    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        _credential(s, persona.id)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        approval_svc.decide(s, item_id, "approve")
        s.commit()
    with Session(get_engine()) as s:
        result = publisher_svc.publish(s, item_id, actor="user")
        s.commit()
    assert result["mode"] == "dry_run"
    assert result["sent"] is False
    assert result["payload"]["image_url"].startswith("http://127.0.0.1:8000/assets/")
