"""Instagram-replica preview — one item, rendered the way a phone feed would show it.

Why this exists
---------------
Review used to be a form: caption in a textarea, media in a thumbnail, numbers in a
table. The product requirement is the opposite — the operator should see *the post on
Instagram* before they approve it, because that is the only rendering that answers the
question they are actually being asked ("would I stop scrolling for this?").

So this module assembles, for one content item, exactly the fields an Instagram post
card needs: the persona's handle and avatar, the media, the caption with the AI
disclosure already applied, and — when the item is already live — the reading a human
recorded off the real post.

Deliberate limits
-----------------
* Read-only. No approval, no publish, no schedule, no feedback write. Silence here
  cannot move an item through the pipeline.
* No invented engagement. A draft has no likes, so the card renders "not posted yet"
  rather than a plausible-looking ``0`` or a fake number. Anything numeric in
  ``reading`` came from an operator typing what they saw on the live post.
* Same caption resolution as the publishing hand-off (:mod:`handoff`), so what the
  replica shows and what the operator pastes cannot drift apart.
"""

from __future__ import annotations

from pathlib import Path

from sqlmodel import Session, desc, select

from ..models import ContentItem, IdentityKit, Persona, PostFeedback
from . import feedback
from .export_bundle import resolve_asset
from .handoff import _asset_url, _caption_and_source


class PreviewError(RuntimeError):
    """Unknown item or persona; the message is safe to show the operator."""


def _avatar_url(session: Session, persona: Persona, root: Path) -> str:
    """The persona's own reference face, for the post header.

    Prefers the kit's first canonical view, then the face embedding reference. Falls
    back to "" so the UI can draw a monogram instead of a broken image.
    """
    kit = session.exec(
        select(IdentityKit)
        .where(IdentityKit.persona_id == persona.id)
        .order_by(desc(IdentityKit.version))
    ).first()
    if kit is None:
        return ""
    candidates: list[str] = []
    views = (kit.canonical_refs or {}).get("views") or []
    if isinstance(views, list):
        candidates.extend(str(v) for v in views if v)
    if kit.face_embedding_ref:
        candidates.append(kit.face_embedding_ref)
    for value in candidates:
        path = resolve_asset(value, root)
        if path is not None:
            return _asset_url(path, root)
    return ""


def _permalink(item: ContentItem, latest: dict | None) -> str:
    """Where the live post sits: newest recorded reading first, else what the record says.

    ``published_as`` is written when the operator records the manual post, so it is the
    fallback rather than the source of truth once a reading exists.
    """
    if latest and latest.get("permalink"):
        return str(latest["permalink"])
    return item.published_as or ""


def _reading_out(row: PostFeedback) -> dict:
    return {
        "id": row.id,
        "likes": row.likes,
        "saves": row.saves,
        "comments": row.comments,
        "reach": row.reach,
        "rate": feedback.engagement_rate(row),
        "note": row.note,
        "permalink": row.permalink,
        "captured_at": row.captured_at.isoformat(),
    }


def _readings_for(session: Session, item_id: str, *, limit: int = 10) -> list[dict]:
    rows = session.exec(
        select(PostFeedback)
        .where(PostFeedback.content_item_id == item_id)
        .order_by(desc(PostFeedback.captured_at))
        .limit(limit)
    ).all()
    return [_reading_out(row) for row in rows]


def preview(session: Session, content_item_id: str, *, root: Path) -> dict:
    """Everything the replica card needs for one item, in one round trip."""
    item = session.get(ContentItem, content_item_id)
    if item is None:
        raise PreviewError(f"unknown content item {content_item_id!r}")
    persona = session.get(Persona, item.persona_id)
    if persona is None:
        raise PreviewError(f"content item {content_item_id!r} has no persona")

    caption, caption_row, caption_source = _caption_and_source(session, item)
    asset = resolve_asset(item.payload_path, root)
    readings = _readings_for(session, item.id)
    latest = readings[0] if readings else None

    live = item.status == "published"
    return {
        "id": item.id,
        "kind": item.kind,
        "status": item.status,
        "created_at": item.created_at.isoformat(),
        "persona": {
            "slug": persona.slug,
            "handle": persona.account_handle,
            "name": persona.display_name,
            "avatar": _avatar_url(session, persona, root),
            "bio": persona.bio or "",
        },
        "media": {
            "url": _asset_url(asset, root),
            "filename": asset.name,
        } if asset is not None else None,
        "caption": caption,
        "caption_source": caption_source,
        "caption_item_id": caption_row.id if caption_row else None,
        "disclosure_line": persona.disclosure_line or "",
        "has_disclosure": bool(
            persona.disclosure_line and persona.disclosure_line in caption
        ),
        # A live post says where it went; a draft says so explicitly instead of
        # pretending to have a permalink.
        "permalink": _permalink(item, latest) if live else "",
        "published": live,
        "readings": readings,
        "reading": latest,
        "reading_count": len(readings),
        # The four steps of the manual lane, shown next to the card so the replica
        # never reads as "we will post this for you".
        "handoff_required": not live,
    }


def board(session: Session, persona_slug: str, *, root: Path, limit: int = 30) -> dict:
    """Published items for one persona, newest first — the feedback-capture view.

    Only ``published`` rows appear: the point of this list is "which live posts still
    need a reading", and a draft has nothing to read.
    """
    persona = session.exec(select(Persona).where(Persona.slug == persona_slug)).first()
    if persona is None:
        raise PreviewError(f"unknown persona {persona_slug!r}")
    items = session.exec(
        select(ContentItem)
        .where(ContentItem.persona_id == persona.id,
               ContentItem.status == "published")
        .order_by(desc(ContentItem.status_changed_at))
        .limit(limit)
    ).all()
    posts = []
    for item in items:
        data = preview(session, item.id, root=root)
        posts.append({
            "id": data["id"],
            "kind": data["kind"],
            "media": data["media"],
            "caption": data["caption"],
            "permalink": data["permalink"],
            "published_at": item.status_changed_at.isoformat(),
            "reading": data["reading"],
            "reading_count": data["reading_count"],
        })
    return {
        "persona": {
            "slug": persona.slug,
            "handle": persona.account_handle,
            "name": persona.display_name,
            "avatar": _avatar_url(session, persona, root),
            # Needed by the feedback view to label whether the live caption still
            # carries the AI disclosure line.
            "disclosure_line": persona.disclosure_line or "",
        },
        "posts": posts,
        "unread_posts": [p["id"] for p in posts if p["reading"] is None],
    }