"""H4/S6: no path to published without an approved ApprovalQueue row decided by 'user'."""

from __future__ import annotations

import pytest
from sqlmodel import Session, select

from app.db import get_engine
from app.models import AccountCredential, ApprovalQueue, ContentItem, Persona
from app.services import approval as approval_svc
from app.services import publisher as publisher_svc


def _draft(session, persona_id, *, disclosure=True, kind="image"):
    item = ContentItem(persona_id=persona_id, kind=kind, status="draft", disclosure=disclosure,
                       payload_path="x.png", caption="hello")
    session.add(item)
    session.flush()
    session.add(ApprovalQueue(content_item_id=item.id, status="pending"))
    session.flush()
    return item


def test_publish_blocked_without_approval(persona):
    """H4/S6: publishing an unapproved draft is rejected."""
    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        with pytest.raises(publisher_svc.PublishError, match="approved"):
            publisher_svc.publish(s, item_id)


def test_approval_requires_disclosure(persona):
    with Session(get_engine()) as s:
        item = _draft(s, persona.id, disclosure=False)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        with pytest.raises(approval_svc.ApprovalError, match="disclosure"):
            approval_svc.decide(s, item_id, "approve")
        # reject is still allowed
        approval_svc.decide(s, item_id, "reject")
        s.commit()


def test_only_user_may_decide(persona):
    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        with pytest.raises(approval_svc.ApprovalError, match="only the human user"):
            approval_svc.decide(s, item_id, "approve", actor="system:scheduler")


def test_approve_then_dry_run_publish(persona):
    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        session_add_cred(s, persona.id)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        approval_svc.decide(s, item_id, "approve")
        s.commit()
    with Session(get_engine()) as s:
        result = publisher_svc.publish(s, item_id)
        assert result["mode"] == "dry_run"
        assert result["sent"] is False
        s.commit()
    with Session(get_engine()) as s:
        assert s.get(ContentItem, item_id).status == "approved"  # dry run does not flip to published


def test_kill_switch_blocks_publish(persona):
    from app.config import get_settings

    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        session_add_cred(s, persona.id)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        approval_svc.decide(s, item_id, "approve")
        s.commit()
    old = get_settings().global_kill_switch
    get_settings().global_kill_switch = True
    try:
        with Session(get_engine()) as s:
            with pytest.raises(publisher_svc.PublishError, match="kill switch"):
                publisher_svc.publish(s, item_id)
    finally:
        get_settings().global_kill_switch = old


def test_expired_approval_request_cannot_be_decided(persona):
    """ARCHITECTURE §4.2: unreviewed drafts expire. A stale queue must not be approvable."""
    from datetime import datetime, timedelta, timezone

    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        s.flush()
        q = s.exec(select(ApprovalQueue).where(
            ApprovalQueue.content_item_id == item.id)).first()
        q.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        s.add(q)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        with pytest.raises(approval_svc.ApprovalError, match="expired"):
            approval_svc.decide(s, item_id, "approve")
        # ...and the rejection path is closed too, so the row cannot be quietly cleared
        with pytest.raises(approval_svc.ApprovalError, match="expired"):
            approval_svc.decide(s, item_id, "reject")


def test_unexpired_approval_request_still_decides(persona):
    from datetime import datetime, timedelta, timezone

    with Session(get_engine()) as s:
        item = _draft(s, persona.id)
        s.flush()
        q = s.exec(select(ApprovalQueue).where(
            ApprovalQueue.content_item_id == item.id)).first()
        q.expires_at = datetime.now(timezone.utc) + timedelta(days=7)
        s.add(q)
        s.commit()
        item_id = item.id
    with Session(get_engine()) as s:
        approval_svc.decide(s, item_id, "approve")
        s.commit()
    with Session(get_engine()) as s:
        assert s.get(ContentItem, item_id).status == "approved"


def session_add_cred(session, persona_id):
    session.add(AccountCredential(persona_id=persona_id, ig_user_id="ig_123",
                                  token_ciphertext=b"x", dry_run_only=True))
    session.flush()
