"""A rejected item must be able to say why it was rejected.

Two write paths used to lose the reason:

* ``approval.decide(..., "reject", note=...)`` kept the operator's note on the queue row
  only, so the Content view -- which reads the item -- could not show it.
* ``content_service`` refused an item for low consistency but wrote the score only into
  the audit payload, which is stored hashed and cannot be read back.

Both now land in ``ContentItem.detail``, which is what ``api.core._rejection_reason``
reads.
"""
from sqlmodel import Session

from app.db import get_engine
from app.models import ApprovalQueue, ContentItem
from app.services import approval as approval_svc


def _draft_with_pending_queue(session, persona, **detail):
    item = ContentItem(persona_id=persona.id, kind="text", status="draft",
                       caption="hello", disclosure=True, detail=detail or None)
    session.add(item)
    session.flush()
    session.add(ApprovalQueue(content_item_id=item.id, status="pending"))
    session.flush()
    return item


def test_operator_note_becomes_the_recorded_reason(persona):
    with Session(get_engine()) as s:
        item = _draft_with_pending_queue(s, persona)
        item_id = item.id
        approval_svc.decide(s, item_id, "reject", note="hands are wrong in frame 3")
        s.commit()

    with Session(get_engine()) as s:
        item = s.get(ContentItem, item_id)
        assert item.status == "rejected"
        assert item.detail["reason"] == "hands are wrong in frame 3"
        from app.api.core import _content_out
        assert _content_out(item)["rejection_reason"] == "hands are wrong in frame 3"


def test_rejecting_without_a_note_does_not_invent_one(persona):
    with Session(get_engine()) as s:
        item = _draft_with_pending_queue(s, persona)
        item_id = item.id
        approval_svc.decide(s, item_id, "reject")
        s.commit()

    with Session(get_engine()) as s:
        item = s.get(ContentItem, item_id)
        assert item.status == "rejected"
        assert (item.detail or {}).get("reason") is None


def test_rejection_note_does_not_clobber_the_gate_detail(persona):
    """A gate violation recorded at generation time must survive a later rejection."""
    gate = {"gate_result": {"passed": False, "violations": ["missing_disclosure"]}}
    with Session(get_engine()) as s:
        item = _draft_with_pending_queue(s, persona, **gate)
        item_id = item.id
        approval_svc.decide(s, item_id, "reject", note="off-brand")
        s.commit()

    with Session(get_engine()) as s:
        detail = s.get(ContentItem, item_id).detail
        assert detail["gate_result"]["violations"] == ["missing_disclosure"]
        assert detail["reason"] == "off-brand"


def test_approval_never_writes_a_reason(persona):
    with Session(get_engine()) as s:
        item = _draft_with_pending_queue(s, persona)
        item_id = item.id
        approval_svc.decide(s, item_id, "approve", note="looks good")
        s.commit()

    with Session(get_engine()) as s:
        item = s.get(ContentItem, item_id)
        assert item.status == "approved"
        assert (item.detail or {}).get("reason") is None
