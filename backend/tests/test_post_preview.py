"""Instagram-replica preview: what the operator sees before approving.

Two things matter here and both are about honesty. The card must render the *real*
post — same disclosure-applied caption as the publishing hand-off — and it must never
present engagement it does not have, because a draft with plausible-looking numbers
would read as "already posted".

The third thing is restraint: preview is read-only. None of these calls may move an
item, queue it, or write a reading.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.models import ApprovalQueue, AuditLog, ContentItem, IdentityKit
from app.services import feedback, post_preview
from sqlmodel import Session, select


def _png(root: Path, rel: str = "assets/personas/ananya/reference/front.png") -> str:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
    return rel


def _item(session: Session, persona, *, status="draft", caption="a small honest moment",
          payload="", kind="image", url="") -> ContentItem:
    item = ContentItem(persona_id=persona.id, kind=kind, status=status,
                       caption=caption, payload_path=payload,
                       detail={"publish": {"url": url}} if url else {})
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


# ------------------------------------------------------------------ the card ---
def test_draft_card_has_identity_media_and_disclosure(persona, session_scope, studio_env):
    rel = _png(studio_env)
    item = _item(session_scope, persona, payload=rel)

    card = post_preview.preview(session_scope, item.id, root=studio_env)

    assert card["persona"]["handle"] == persona.account_handle
    assert card["persona"]["name"] == persona.display_name
    assert card["media"] == {"url": "/assets/personas/ananya/reference/front.png",
                             "filename": "front.png"}
    assert card["published"] is False
    assert card["handoff_required"] is True
    assert persona.disclosure_line in card["caption"]
    assert card["has_disclosure"] is True


def test_draft_has_no_engagement_and_no_permalink(persona, session_scope, studio_env):
    """No likes, no permalink — the card must not look like a live post."""
    item = _item(session_scope, persona)
    card = post_preview.preview(session_scope, item.id, root=studio_env)
    assert card["reading"] is None
    assert card["readings"] == []
    assert card["permalink"] == ""


def test_missing_media_is_none_not_a_broken_url(persona, session_scope, studio_env):
    item = _item(session_scope, persona, payload="assets/personas/ananya/missing.png")
    card = post_preview.preview(session_scope, item.id, root=studio_env)
    assert card["media"] is None


def test_media_outside_the_studio_tree_is_refused(persona, session_scope, studio_env):
    item = _item(session_scope, persona, payload="../../etc/passwd")
    card = post_preview.preview(session_scope, item.id, root=studio_env)
    assert card["media"] is None


def test_avatar_uses_the_kit_reference_view(persona, session_scope, studio_env):
    _png(studio_env)
    kit = session_scope.exec(
        select(IdentityKit).where(IdentityKit.persona_id == persona.id)
    ).first()
    kit.canonical_refs = {"views": ["assets/personas/ananya/reference/front.png"]}
    session_scope.add(kit)
    session_scope.commit()

    item = _item(session_scope, persona)
    card = post_preview.preview(session_scope, item.id, root=studio_env)
    assert card["persona"]["avatar"] == "/assets/personas/ananya/reference/front.png"


def test_avatar_falls_back_to_empty_when_unset(persona, session_scope, studio_env):
    """db_init wipes kit refs: the UI must get "" and draw a monogram, not a 404."""
    item = _item(session_scope, persona)
    card = post_preview.preview(session_scope, item.id, root=studio_env)
    assert card["persona"]["avatar"] == ""


# --------------------------------------------------------------- live post ---
def test_published_card_carries_the_reading(persona, session_scope, studio_env):
    item = _item(session_scope, persona, status="published", url="https://instagram.com/p/abc")
    feedback.record(session_scope, item.id, likes=41, saves=6, comments=3, reach=520,
                    note="the doorway light carried it")
    session_scope.commit()

    card = post_preview.preview(session_scope, item.id, root=studio_env)

    assert card["published"] is True
    assert card["handoff_required"] is False
    assert card["reading"]["likes"] == 41
    assert card["reading"]["reach"] == 520
    assert card["reading"]["permalink"] == "https://instagram.com/p/abc"
    assert card["permalink"] == "https://instagram.com/p/abc"
    assert card["reading_count"] == 1


def test_readings_are_newest_first(persona, session_scope, studio_env):
    from datetime import UTC, datetime, timedelta

    item = _item(session_scope, persona, status="published")
    now = datetime.now(UTC)
    feedback.record(session_scope, item.id, likes=5, captured_at=now - timedelta(days=1))
    feedback.record(session_scope, item.id, likes=60, captured_at=now)
    session_scope.commit()

    card = post_preview.preview(session_scope, item.id, root=studio_env)
    assert [r["likes"] for r in card["readings"]] == [60, 5]
    assert card["reading"]["likes"] == 60


def test_published_without_reading_is_still_published(persona, session_scope, studio_env):
    item = _item(session_scope, persona, status="published")
    card = post_preview.preview(session_scope, item.id, root=studio_env)
    assert card["published"] is True
    assert card["reading"] is None


# ----------------------------------------------------------------- the board ---
def test_board_lists_published_only_newest_first(persona, session_scope, studio_env):
    _item(session_scope, persona, status="draft")
    first = _item(session_scope, persona, status="published")
    second = _item(session_scope, persona, status="published")

    board = post_preview.board(session_scope, persona.slug, root=studio_env)

    ids = [p["id"] for p in board["posts"]]
    assert ids == [second.id, first.id]
    assert board["persona"]["handle"] == persona.account_handle
    assert board["unread_posts"] == [second.id, first.id]


def test_board_points_at_posts_that_still_need_a_reading(persona, session_scope, studio_env):
    read = _item(session_scope, persona, status="published")
    feedback.record(session_scope, read.id, likes=12)
    unread = _item(session_scope, persona, status="published")
    session_scope.commit()

    board = post_preview.board(session_scope, persona.slug, root=studio_env)

    assert board["unread_posts"] == [unread.id]
    assert next(p for p in board["posts"] if p["id"] == read.id)["reading"]["likes"] == 12


def test_board_refuses_unknown_persona(session_scope, studio_env):
    with pytest.raises(post_preview.PreviewError, match="unknown persona"):
        post_preview.board(session_scope, "no-such-persona", root=studio_env)


# ------------------------------------------------------------------ restraint ---
def test_unknown_item_is_refused(session_scope, studio_env):
    with pytest.raises(post_preview.PreviewError, match="unknown content item"):
        post_preview.preview(session_scope, "does-not-exist", root=studio_env)


def test_preview_moves_nothing(persona, session_scope, studio_env):
    """Rendering a card must not approve, queue, publish, or audit anything."""
    item = _item(session_scope, persona, status="review")
    before = (item.status, item.status_changed_at)
    queue_before = len(session_scope.exec(select(ApprovalQueue)).all())
    audit_before = len(session_scope.exec(select(AuditLog)).all())

    post_preview.preview(session_scope, item.id, root=studio_env)
    post_preview.board(session_scope, persona.slug, root=studio_env)
    session_scope.commit()
    session_scope.refresh(item)

    assert (item.status, item.status_changed_at) == before
    assert len(session_scope.exec(select(ApprovalQueue)).all()) == queue_before
    assert len(session_scope.exec(select(AuditLog)).all()) == audit_before


def test_preview_never_carries_raw_metric_text_into_the_caption(persona, session_scope, studio_env):
    """A note on a reading is operator prose; it must not leak into the post caption."""
    item = _item(session_scope, persona, status="published", caption="doorway light")
    feedback.record(session_scope, item.id, likes=99, note="LIKES=99 eyeballs")
    session_scope.commit()

    card = post_preview.preview(session_scope, item.id, root=studio_env)
    assert "99" not in card["caption"]
    assert "eyeballs" not in card["caption"]