"""Caption resolution for the manual lane.

An image row has no words of its own, and the generation-time pairing does not survive
rejection: when the paired image is rejected the caption is left pointing at a dead row.
These tests pin the replacement rule — borrow only an *approved* caption, prefer the one
paired into this image, and always say where the words came from so the operator never
pastes text they have not seen.

Each test gets its own persona: the DB fixture is shared across the module, and the
``persona`` fallback would otherwise borrow a caption left behind by an earlier test.
"""

from __future__ import annotations

import uuid

from app.db import get_engine
from app.models import ApprovalQueue, ContentItem, Persona
from app.services import handoff
from sqlmodel import Session

LABEL = "AI-generated image"


def _persona() -> str:
    p = Persona(slug=f"cap-{uuid.uuid4().hex[:8]}", display_name="Cap Test",
                account_handle="@cap_test_handle", disclosure_line=LABEL)
    with Session(get_engine()) as s:
        s.add(p)
        s.commit()
        return p.id


def _image(root, pid, *, caption="", approve=True, name=None):
    name = name or f"{uuid.uuid4().hex[:8]}.png"
    payload = f"assets/media/{name}"
    target = root / payload
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"fake-png-bytes")
    (target.parent / (target.name + ".c2pa.json")).write_text('{"ai_generated":true}',
                                                             encoding="utf-8")
    item = ContentItem(persona_id=pid, kind="image", status="approved",
                       payload_path=payload, caption=caption, disclosure=True)
    with Session(get_engine()) as s:
        s.add(item)
        s.commit()
        s.refresh(item)
        if approve:
            s.add(ApprovalQueue(content_item_id=item.id, status="approved", decided_by="user"))
            s.commit()
        return item.id


def _caption(pid, text, paired_into=None, approve=True, status="approved"):
    item = ContentItem(persona_id=pid, kind="caption", status=status,
                       caption=text, disclosure=True,
                       detail={"paired_into": paired_into} if paired_into else {})
    with Session(get_engine()) as s:
        s.add(item)
        s.commit()
        s.refresh(item)
        if approve:
            s.add(ApprovalQueue(content_item_id=item.id, status="approved", decided_by="user"))
            s.commit()
        return item.id


def _packet(img, root):
    return handoff.packet(Session(get_engine()), img, root=root)


def _ready(root):
    return {row["id"]: row for row in handoff.ready(Session(get_engine()), root=root)}


def test_own_caption_wins(db_init):
    pid = _persona()
    img = _image(db_init, pid, caption="Delhi rooftop, 6pm.")
    _caption(pid, "Some other approved line.")
    packet = _packet(img, db_init)
    assert packet["caption_source"] == "own"
    assert packet["caption"].startswith("Delhi rooftop, 6pm.")


def test_borrows_the_caption_paired_into_this_image(db_init):
    pid = _persona()
    img = _image(db_init, pid, name="paired.png")
    cap = _caption(pid, "Chai stall, Sunday.", paired_into=img)
    packet = _packet(img, db_init)
    assert packet["caption_source"] == "paired"
    assert packet["caption_item_id"] == cap
    assert "Chai stall, Sunday." in packet["caption"]
    assert packet["blocked"] == []


def test_falls_back_to_newest_approved_caption_when_pairing_is_dead(db_init):
    pid = _persona()
    img = _image(db_init, pid, name="orphan.png")
    _caption(pid, "This one is paired into a rejected image.", paired_into="deadbeef")
    newest = _caption(pid, "Newest approved line.")
    packet = _packet(img, db_init)
    assert packet["caption_source"] == "persona"
    assert packet["caption_item_id"] == newest
    assert "Newest approved line." in packet["caption"]


def test_never_borrows_a_rejected_caption(db_init):
    pid = _persona()
    img = _image(db_init, pid, name="strict.png")
    _caption(pid, "Rejected words.", paired_into=img, approve=False, status="rejected")
    packet = _packet(img, db_init)
    assert packet["caption_source"] == ""
    assert packet["caption"] == ""
    assert any("empty caption" in b for b in packet["blocked"])


def test_ready_flags_an_image_with_no_approved_caption(db_init):
    pid = _persona()
    img = _image(db_init, pid, name="bare.png")
    rows = _ready(db_init)
    assert img in rows
    assert rows[img]["ready"] is False
    assert any("no approved caption" in r for r in rows[img]["reasons"])


def test_ready_offers_an_image_once_a_caption_is_approved(db_init):
    pid = _persona()
    img = _image(db_init, pid, name="offered.png")
    assert _ready(db_init)[img]["ready"] is False
    _caption(pid, "Now it has words.", paired_into=img)
    row = _ready(db_init)[img]
    assert row["ready"] is True
    assert row["caption_source"] == "paired"
    assert "Now it has words." in row["caption_preview"]


def test_disclosure_line_is_appended_to_a_borrowed_caption(db_init):
    pid = _persona()
    img = _image(db_init, pid, name="label.png")
    _caption(pid, "No label here.", paired_into=img)
    packet = _packet(img, db_init)
    assert LABEL in packet["caption"]
    assert packet["has_disclosure"] is True