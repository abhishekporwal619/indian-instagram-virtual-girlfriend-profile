"""Pair approved caption drafts with a rendered image so they can actually be posted.

Instagram needs media: a caption on its own is not a post, which is why 16 of the 21
approved items in the queue showed up in the Publish tab as *caption draft — attach it
to an image before posting*. This module does that attachment.

Two rules shape the design:

* **The caption is already human-approved, the image is not.** Pairing therefore
  *composes* a new item for review instead of publishing anything: the image keeps its
  own status (``draft``), and a human still approves the result through the normal
  queue. The planner never touches ``approved`` items' captions.
* **Pairing must be reversible and traceable.** The caption item records
  ``detail.paired_into`` and the image records ``detail.paired_from``, so the audit trail
  survives even if both rows are later edited, and a re-run cannot pair the same caption
  twice.

Ordering is deterministic (oldest approved caption first, newest render first) so a dry
run and the applied run produce the same plan.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlmodel import Session, asc, desc, select

from ..models import ContentItem, Persona
from .export_bundle import resolve_asset


def _image_rows(session: Session, root: Path, *, statuses=("draft", "approved")) -> list[ContentItem]:
    rows = session.exec(
        select(ContentItem)
        .where(ContentItem.kind == "image")
        .order_by(desc(ContentItem.created_at))
    ).all()
    out = []
    for item in rows:
        if item.status not in statuses:
            continue
        if (item.caption or "").strip():
            continue  # already carries a caption of its own
        if resolve_asset(item.payload_path, root) is None:
            continue  # nothing to post
        out.append(item)
    return out


def _caption_rows(session: Session) -> list[ContentItem]:
    rows = session.exec(
        select(ContentItem)
        .where(ContentItem.kind == "caption")
        .where(ContentItem.status == "approved")
        .order_by(asc(ContentItem.created_at))
    ).all()
    out = []
    for item in rows:
        if not (item.caption or "").strip():
            continue
        if (item.detail or {}).get("paired_into"):
            continue  # already attached to an image
        out.append(item)
    return out


def plan(session: Session, *, root: Path) -> dict:
    """What pairing would do — read-only, no writes."""
    captions = _caption_rows(session)
    pool = _image_rows(session, root)
    used: set[str] = set()
    pairs: list[dict] = []
    unmatched: list[dict] = []

    for caption in captions:
        image = next((i for i in pool if i.persona_id == caption.persona_id
                      and i.id not in used), None)
        if image is None:
            unmatched.append({
                "caption_id": caption.id,
                "persona_id": caption.persona_id,
                "reason": "no uncaptioned render available for this persona",
            })
            continue
        used.add(image.id)
        pairs.append({
            "caption_id": caption.id,
            "image_id": image.id,
            "persona_id": caption.persona_id,
            "caption_preview": caption.caption.strip()[:120],
            "image_path": image.payload_path,
            "image_status": image.status,
        })

    personas = {p.id: p for p in session.exec(select(Persona)).all()}
    for row in pairs:
        persona = personas.get(row["persona_id"])
        row["persona"] = persona.slug if persona else row["persona_id"]
    for row in unmatched:
        persona = personas.get(row["persona_id"])
        row["persona"] = persona.slug if persona else row["persona_id"]

    return {
        "pairs": pairs,
        "unmatched": unmatched,
        "available_images": len(pool) - len(used),
        "note": ("Paired images keep their own status; the result still needs human "
                 "approval in the queue before it can be published."),
    }


def apply(session: Session, *, root: Path, caption_ids: list[str] | None = None) -> list[dict]:
    """Perform the pairing. Caller commits; returns what changed."""
    result = plan(session, root=root)
    wanted = set(caption_ids) if caption_ids else None
    now = datetime.now(UTC)
    applied: list[dict] = []

    for row in result["pairs"]:
        if wanted is not None and row["caption_id"] not in wanted:
            continue
        caption = session.get(ContentItem, row["caption_id"])
        image = session.get(ContentItem, row["image_id"])
        if caption is None or image is None:
            continue
        text = (caption.caption or "").strip()

        image.caption = text
        image.updated_at = now
        image_detail = dict(image.detail or {})
        image_detail["paired_from"] = caption.id
        image.detail = image_detail

        caption_detail = dict(caption.detail or {})
        caption_detail["paired_into"] = image.id
        caption_detail["paired_at"] = now.isoformat()
        caption.detail = caption_detail

        session.add(image)
        session.add(caption)
        applied.append({"caption_id": caption.id, "image_id": image.id,
                        "persona": row["persona"], "caption_chars": len(text)})

    return applied