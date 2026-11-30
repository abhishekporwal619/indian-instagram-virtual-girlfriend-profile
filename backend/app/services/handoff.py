"""Manual publishing hand-off — the operator posts, the studio prepares and records.

Why this lane exists
--------------------
Publishing policy in ``.hermes.md`` allows exactly two things: the official Instagram
Graph API (per-account tokens, currently dry-run only) and a *manual* export bundle the
owner posts by hand. Anything that drives instagram.com for them — headless browser,
mobile API, session cookie replay — is explicitly out, because it breaks Instagram's
terms and puts the persona accounts at risk of a permanent ban, which is the one failure
the studio cannot recover from.

So this module makes the manual lane *operable* rather than an afterthought:

* ``packet()`` assembles exactly what a human needs to post one approved item — the
  labelled media file, the caption with the AI disclosure already appended, the
  disclosure plate and C2PA sidecar, a checksum to prove what was posted, and the four
  steps in order.
* ``ready()`` lists approved items that are actually postable (media present on disk)
  so the operator never opens a packet that turns out to be empty.
* ``record_manual()`` writes the permalink back afterwards. That is the only way an
  item reaches ``status='published'`` without a Graph API call, and it still goes
  through :func:`approval.assert_publishable`, so H3 (disclosure) and H4 (a human
  approval row) are enforced on this path too.

Nothing here makes an outbound request. The permalink is typed or pasted by the person
who actually posted, and it is validated as an instagram.com permalink before it is
accepted — a typo cannot silently mark an item published.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path

from sqlmodel import Session, desc, select

from ..audit import append_audit
from ..models import ContentItem, Persona
from . import guardrails
from .approval import ApprovalError, assert_publishable
from .export_bundle import resolve_asset

# https://www.instagram.com/p/Cabc123XYZ/ · /reel/Cabc123XYZ/ · /{handle}/p/Cabc123XYZ/
_PERMALINK = re.compile(
    r"^https://(?:www\.)?instagram\.com/(?:[A-Za-z0-9_.]{2,30}/)?(?:p|reel|tv)/([A-Za-z0-9_-]{5,})/?$"
)

STEPS = [
    "Download the labelled media below (the AI label is baked into the file).",
    "Copy the caption — it already ends with this persona's disclosure line.",
    "Post it yourself on instagram.com in your own browser.",
    "Paste the post's permalink back here so the studio records where it went.",
]


class HandoffError(RuntimeError):
    """The item cannot be handed off as-is; the message is safe to show the operator."""


def normalise_permalink(url: str) -> str:
    """Return a canonical permalink, or raise HandoffError.

    Share links carry ``?igsh=...``; stripping the query keeps the stored record stable
    so a re-paste of the same post is recognised instead of looking like a new one.
    """
    raw = (url or "").strip()
    if not raw:
        raise HandoffError("a permalink is required to record a manual post")
    clean = raw.split("?", 1)[0].split("#", 1)[0].rstrip("/") + "/"
    if not _PERMALINK.match(clean):
        raise HandoffError(
            "that is not an instagram.com post permalink "
            "(expected https://www.instagram.com/p/<shortcode>/ or /reel/<shortcode>/)"
        )
    return clean


def _disclose(text: str, persona: Persona | None) -> str:
    """Append the disclosure line if the label requirement is on and it is missing."""
    caption = (text or "").rstrip()
    if not caption:
        # Never manufacture a caption out of the label alone: an empty caption is a
        # blocker for the caller to flag, not something to paper over.
        return ""
    if (guardrails.require_label() and persona and persona.disclosure_line
            and persona.disclosure_line not in caption):
        caption = f"{caption}\n\n{persona.disclosure_line}".strip()
    return caption


def disclosed_caption(item: ContentItem, persona: Persona | None) -> str:
    """The caption a human should paste: the item's text plus the disclosure line.

    Same rule as ``publisher.build_graph_payload`` so the two lanes cannot drift — if
    the label requirement is on and the caption lacks the line, it is appended.
    """
    return _disclose(item.caption or "", persona)


def _approved_caption_for(session: Session, item: ContentItem) -> tuple[ContentItem | None, str]:
    """The caption a human already approved for this image, or ``(None, "")``.

    Image rows carry no text of their own, and the generation-time pairing is a hint:
    when the paired image is rejected the caption is left pointing at a dead row. So
    resolve in order of confidence and name the source, so the packet never silently
    borrows words the operator did not look at:

    * ``own``    — the item's own caption text;
    * ``paired`` — an approved caption whose ``detail.paired_into`` is this image;
    * ``persona``— the newest approved caption for the same persona.
    """
    rows = session.exec(
        select(ContentItem)
        .where(ContentItem.kind == "caption",
               ContentItem.status == "approved",
               ContentItem.persona_id == item.persona_id)
        .order_by(desc(ContentItem.status_changed_at))
    ).all()
    rows = [row for row in rows if (row.caption or "").strip()]
    for row in rows:
        if (row.detail or {}).get("paired_into") == item.id:
            return row, "paired"
    if rows:
        return rows[0], "persona"
    return None, ""


def _caption_and_source(session: Session, item: ContentItem) -> tuple[str, ContentItem | None, str]:
    """Resolved caption text (disclosure applied) plus the row it came from."""
    if (item.caption or "").strip():
        return _disclose(item.caption, session.get(Persona, item.persona_id)), item, "own"
    source, how = _approved_caption_for(session, item)
    persona = session.get(Persona, item.persona_id)
    return _disclose(source.caption if source else "", persona), source, how


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _asset_url(path: Path, root: Path) -> str:
    """One URL shape for the frontend: ``/assets/<path-inside-assets>``.

    Stored paths already start with ``assets/`` (they are relative to the project
    root), so re-prefixing them yields ``/assets/assets/...`` — which the dev proxy
    then serves as a 404. Strip the folder before prefixing.
    """
    rel = path.relative_to(root).as_posix()
    if rel.startswith("assets/"):
        rel = rel[len("assets/"):]
    return "/assets/" + rel


def _media(item: ContentItem, root: Path) -> tuple[Path | None, Path | None, Path | None]:
    asset = resolve_asset(item.payload_path, root)
    label = resolve_asset(item.disclosure_label_path, root)
    c2pa = resolve_asset(item.c2pa_path, root)
    if c2pa is None and asset is not None:
        companion = asset.with_name(asset.name + ".c2pa.json")
        c2pa = companion if companion.is_file() else None
    return asset, label, c2pa


def _approved_queue_row(session: Session, item: ContentItem):
    from ..models import ApprovalQueue

    return session.exec(
        select(ApprovalQueue)
        .where(ApprovalQueue.content_item_id == item.id,
               ApprovalQueue.status == "approved",
               ApprovalQueue.decided_by == "user")
        .order_by(desc(ApprovalQueue.decided_at))
    ).first()


def packet(session: Session, content_item_id: str, *, root: Path) -> dict:
    """Everything a human needs to post one approved item, or HandoffError."""
    try:
        item, queue = assert_publishable(session, content_item_id)
    except ApprovalError as exc:
        raise HandoffError(str(exc)) from exc
    persona = session.get(Persona, item.persona_id)
    asset, label, c2pa = _media(item, root)
    if asset is None:
        if item.kind == "caption":
            raise HandoffError(
                "this is a caption draft — Instagram needs media, so attach it to an image "
                "item or a render before posting"
            )
        raise HandoffError("the media file is missing on disk — regenerate before posting")

    caption, caption_row, caption_source = _caption_and_source(session, item)
    blocked: list[str] = []
    if guardrails.require_label() and not caption.strip():
        blocked.append("empty caption")
    if guardrails.require_label() and persona and persona.disclosure_line and persona.disclosure_line not in caption:
        blocked.append("caption is missing the AI disclosure line")

    return {
        "id": item.id,
        "status": item.status,
        "kind": item.kind,
        "persona": {
            "slug": persona.slug if persona else item.persona_id,
            "name": persona.display_name if persona else "",
            "handle": persona.account_handle if persona else "",
        },
        "caption": caption,
        "caption_chars": len(caption),
        "caption_source": caption_source,
        "caption_item_id": caption_row.id if caption_row else None,
        "has_disclosure": bool(persona and persona.disclosure_line and persona.disclosure_line in caption),
        "blocked": blocked,
        "media": {
            "url": _asset_url(asset, root),
            "filename": asset.name,
            "bytes": asset.stat().st_size,
            "sha256": _sha256(asset),
        },
        "extras": [
            {"kind": "ai_label", "url": _asset_url(label, root), "filename": label.name}
            for label in ([label] if label and label != asset else [])
        ] + ([{"kind": "c2pa", "url": _asset_url(c2pa, root), "filename": c2pa.name}] if c2pa else []),
        "approved_at": queue.decided_at.isoformat() if queue and queue.decided_at else None,
        "approval_note": (queue.decision_note if queue else "") or "",
        "steps": STEPS,
        "post_url": "https://www.instagram.com/",
        "already_published_as": item.published_as if item.status == "published" else None,
    }


def ready(session: Session, *, root: Path, limit: int = 100) -> list[dict]:
    """Approved items that can actually be posted now, newest decision first.

    Deliberately cheap: no hashing, no full caption — this feeds a list, and
    :func:`packet` builds the full hand-off for the one item the operator opens.
    """
    rows = session.exec(
        select(ContentItem)
        .where(ContentItem.status == "approved")
        .order_by(desc(ContentItem.status_changed_at))
        .limit(limit)
    ).all()
    personas = {p.id: p for p in session.exec(select(Persona)).all()}
    out: list[dict] = []
    for item in rows:
        persona = personas.get(item.persona_id)
        asset, label, c2pa = _media(item, root)
        caption, caption_row, caption_source = _caption_and_source(session, item)
        reasons: list[str] = []
        if asset is None:
            paired = (item.detail or {}).get("paired_into")
            if item.kind == "caption" and paired:
                reasons.append(f"paired into image {paired[:8]} — approve that image to post it")
            elif item.kind == "caption":
                reasons.append("caption draft — attach it to an image before posting")
            else:
                reasons.append("media missing on disk")
        if asset is not None and not caption.strip():
            reasons.append("no approved caption for this image — approve a caption first")
        if guardrails.require_label() and persona and persona.disclosure_line \
                and persona.disclosure_line not in caption:
            reasons.append("disclosure line missing from caption")
        queue = _approved_queue_row(session, item)
        if guardrails.require_approval() and queue is None:
            reasons.append("no approval row decided by 'user'")
        out.append({
            "id": item.id,
            "kind": item.kind,
            "persona": persona.slug if persona else item.persona_id,
            "caption_preview": caption[:160],
            "caption_source": caption_source,
            "caption_item_id": caption_row.id if caption_row else None,
            "thumb": _asset_url(asset, root) if asset else None,
            "approved_at": queue.decided_at.isoformat() if queue and queue.decided_at else None,
            "paired_from": (item.detail or {}).get("paired_from") or None,
            "paired_into": (item.detail or {}).get("paired_into") or None,
            "ready": not reasons,
            "reasons": reasons,
        })
    return out


def record_manual(session: Session, content_item_id: str, *, url: str, note: str = "",
                  actor: str = "user") -> dict:
    """Record that a human posted this item by hand. Idempotent for the same permalink."""
    clean = normalise_permalink(url)
    item = session.get(ContentItem, content_item_id)
    if item is None:
        raise HandoffError(f"unknown content item {content_item_id!r}")
    if item.status == "published":
        if (item.published_as or "").endswith(clean):
            return {"id": item.id, "status": item.status, "published_as": item.published_as,
                    "already_recorded": True}
        raise HandoffError(
            f"item is already recorded as {item.published_as!r}; clear that record before "
            "recording a different post"
        )
    try:
        item, queue = assert_publishable(session, content_item_id)
    except ApprovalError as exc:
        raise HandoffError(str(exc)) from exc
    persona = session.get(Persona, item.persona_id)
    caption = disclosed_caption(item, persona)

    now = datetime.now(UTC)
    item.status = "published"
    item.published_as = f"manual:{clean}"
    item.status_changed_at = now
    item.updated_at = now
    detail = dict(item.detail or {})
    detail["publish"] = {
        "mode": "manual",
        "url": clean,
        "recorded_at": now.isoformat(),
        "recorded_by": actor,
        "note": note,
        "queue_id": queue.id if queue else None,
        "caption_sha256": hashlib.sha256(caption.encode("utf-8")).hexdigest(),
    }
    item.detail = detail
    session.add(item)
    append_audit(
        session, actor=actor, action="publish_manual", subject_type="content_item",
        subject_id=item.id,
        payload={"mode": "manual", "url": clean, "caption_sha256": detail["publish"]["caption_sha256"]},
        detail={"queue_id": queue.id if queue else None, "note": note,
                "disclosure": bool(item.disclosure)},
    )
    return {"id": item.id, "status": item.status, "published_as": item.published_as,
            "already_recorded": False}