"""Approval-queue safety: scoped batch decisions and truthful expiry payloads."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app.db import get_engine
from app.models import ApprovalQueue, ContentItem
from app.services import approval as approval_svc


def _draft(s: Session, persona_id: str, *, expires_in_days: int | None = 7):
    item = ContentItem(persona_id=persona_id, kind="image", status="draft",
                       disclosure=True, payload_path="x.png", caption="hello")
    s.add(item)
    s.flush()
    q = ApprovalQueue(content_item_id=item.id, status="pending")
    if expires_in_days is not None:
        q.expires_at = datetime.now(timezone.utc) + timedelta(days=expires_in_days)
    s.add(q)
    s.flush()
    return item


def test_pending_items_without_filter_exposes_persona_and_expiry(persona):
    """Regression: the unfiltered queue call used to raise UnboundLocalError."""
    with Session(get_engine()) as s:
        _draft(s, persona.id)
        s.commit()
        rows = approval_svc.pending_items(s)
    assert len(rows) == 1
    assert rows[0]["persona_slug"] == persona.slug
    assert rows[0]["expired"] is False
    assert rows[0]["remaining_seconds"] is not None


def test_pending_items_marks_expired_rows(persona):
    with Session(get_engine()) as s:
        fresh = _draft(s, persona.id, expires_in_days=7)
        stale = _draft(s, persona.id, expires_in_days=-1)
        s.commit()
        fresh_id, stale_id = fresh.id, stale.id
    with Session(get_engine()) as s:
        rows = {r["content_item_id"]: r for r in approval_svc.pending_items(s)}
        assert rows[fresh_id]["expired"] is False
        assert rows[stale_id]["expired"] is True
        assert rows[stale_id]["remaining_seconds"] == 0
        filtered = approval_svc.pending_items(s, persona_slug=persona.slug)
        assert {r["content_item_id"] for r in filtered} == {fresh_id, stale_id}
        assert approval_svc.pending_items(s, persona_slug="missing-slug") == []


def test_batch_decide_only_touches_selected_subset(persona):
    with Session(get_engine()) as s:
        a, b, c = (_draft(s, persona.id) for _ in range(3))
        s.commit()
        ids = [a.id, b.id, c.id]
    with Session(get_engine()) as s:
        result = approval_svc.batch_decide(s, ids[:1], "approve")
        s.commit()
        assert result["approved"] == ids[:1]
        assert result["errors"] == []
    with Session(get_engine()) as s:
        assert s.get(ContentItem, ids[0]).status == "approved"
        assert s.get(ContentItem, ids[1]).status == "draft"
        assert s.get(ContentItem, ids[2]).status == "draft"
        assert len(s.exec(select(ApprovalQueue).where(
            ApprovalQueue.status == "pending")).all()) == 2
