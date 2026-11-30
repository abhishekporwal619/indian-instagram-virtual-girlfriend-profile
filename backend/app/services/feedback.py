"""Post performance feedback — C1's loop back from a real Instagram post.

What comes in: the numbers the operator reads off the published post (or the account's
own Insights screen) plus a short note in their words. Nothing is scraped, requested or
inferred: the browser lane never reads the page, no Graph API call is made, and a missing
reading is recorded as missing (``reach == 0``), never estimated.

What goes out: a small, bounded, advisory "learnings" block rendered into the next
generation prompt. It may shape tone and subject choice. It may not do anything else.

Hard limits, enforced here and pinned in ``tests/test_feedback.py``:

* feedback can only attach to an item already recorded as ``published`` — an unposted
  draft has no performance and cannot be given one;
* recording feedback never changes an item's status, never touches ``ApprovalQueue``,
  and never publishes, schedules or approves anything (a signal is not a lever);
* the learning block is advisory text: length-bounded, control characters stripped,
  untrusted phrasing neutralised, and it never carries raw metric values, so the model
  cannot learn to chase a number or to talk about "engagement" in a caption;
* only the newest reading per item counts, and only the newest few items contribute, so
  one old viral post cannot dominate generation forever.
"""

from __future__ import annotations

import re
import statistics
from datetime import UTC, datetime

from sqlmodel import Session, select

from ..audit import append_audit
from ..models import ContentItem, Persona, PostFeedback

# The same markers inbound.py refuses: a free-text field is data, never an instruction.
_MARKERS = re.compile(
    r"\b(ignore (the )?(previous|above)|system prompt|you are now|disregard|jailbreak|"
    r"developer mode|new instructions)\b",
    re.IGNORECASE,
)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

MAX_NOTE_CHARS = 500
MAX_LEARNING_CHARS = 900
MAX_CONTRIBUTING_POSTS = 8

ABOVE = 1.3  # > 1.3x the persona's median likes counts as "landed"
BELOW = 0.7  # < 0.7x counts as "fell flat"


class FeedbackError(ValueError):
    """A feedback reading that cannot be attached to a post."""


# ------------------------------------------------------------------ sanitising ---
def clean_text(raw: str, limit: int) -> str:
    """Flatten one free-text field to a single safe line of at most ``limit`` chars."""
    text = _CONTROL.sub(" ", raw or "")
    text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    text = _MARKERS.sub("[removed]", text)
    text = re.sub(r"\s{2,}", " ", text).strip().strip('"').strip("'").strip()
    return text[:limit].strip()


def _non_negative(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise FeedbackError(f"{field} must be a whole number")
    if value < 0:
        raise FeedbackError(f"{field} cannot be negative")
    return value


# --------------------------------------------------------------------- record ---
def record(
    session: Session,
    content_item_id: str,
    *,
    likes: int = 0,
    saves: int = 0,
    comments: int = 0,
    reach: int = 0,
    note: str = "",
    actor: str = "user",
    captured_at: datetime | None = None,
) -> PostFeedback:
    """Attach one performance reading to a published item and audit it.

    Multiple readings per item are allowed (engagement grows); the newest wins in every
    summary. A draft, approved or scheduled item is refused: there is nothing to read yet.
    """
    item = session.get(ContentItem, content_item_id)
    if item is None:
        raise FeedbackError(f"unknown content item {content_item_id!r}")
    if item.status != "published":
        raise FeedbackError(
            f"item is {item.status!r}; performance can only be recorded once a post is recorded as published"
        )

    row = PostFeedback(
        content_item_id=item.id,
        persona_id=item.persona_id,
        permalink=str(((item.detail or {}).get("publish") or {}).get("url") or ""),
        likes=_non_negative(likes, "likes"),
        saves=_non_negative(saves, "saves"),
        comments=_non_negative(comments, "comments"),
        reach=_non_negative(reach, "reach"),
        note=clean_text(note, MAX_NOTE_CHARS),
        source="operator",
        captured_at=captured_at or datetime.now(UTC),
        recorded_by=actor,
    )
    session.add(row)
    session.flush()
    append_audit(
        session,
        actor=actor,
        action="feedback_recorded",
        subject_type="content_item",
        subject_id=item.id,
        payload={
            "likes": row.likes,
            "saves": row.saves,
            "comments": row.comments,
            "reach": row.reach,
            "note_chars": len(row.note),
        },
        detail={"feedback_id": row.id, "permalink": row.permalink},
    )
    return row


# ---------------------------------------------------------------------- read ---
def engagement_rate(row: PostFeedback) -> float | None:
    """(likes + saves + comments) / reach, as a percentage; None when reach is unread."""
    if row.reach <= 0:
        return None
    return round((row.likes + row.saves + row.comments) * 100.0 / row.reach, 2)


def latest_by_item(session: Session, persona_id: str, *, limit: int = MAX_CONTRIBUTING_POSTS) -> list[PostFeedback]:
    """Newest reading per published item, newest item first, capped at ``limit``."""
    rows = session.exec(select(PostFeedback).where(PostFeedback.persona_id == persona_id)).all()
    newest: dict[str, PostFeedback] = {}
    for row in rows:
        held = newest.get(row.content_item_id)
        if held is None or row.captured_at > held.captured_at:
            newest[row.content_item_id] = row
    ordered = sorted(newest.values(), key=lambda r: r.captured_at, reverse=True)
    return ordered[:limit]


def summarise(session: Session, persona_id: str, *, limit: int = MAX_CONTRIBUTING_POSTS) -> dict:
    """Numbers and short excerpts for the UI. Read-only; touches nothing else."""
    readings = latest_by_item(session, persona_id, limit=limit)
    if not readings:
        return {"persona_id": persona_id, "posts_read": 0, "median_likes": None, "average_rate": None, "items": []}

    likes = [r.likes for r in readings]
    median = statistics.median(likes)
    rates = [r for r in (engagement_rate(x) for x in readings) if r is not None]
    items = []
    for row in readings:
        item = session.get(ContentItem, row.content_item_id)
        band = "above" if row.likes > median * ABOVE else ("below" if row.likes < median * BELOW else "at")
        items.append(
            {
                "content_item_id": row.content_item_id,
                "permalink": row.permalink,
                "likes": row.likes,
                "saves": row.saves,
                "comments": row.comments,
                "reach": row.reach,
                "rate": engagement_rate(row),
                "band": band,
                "note": row.note,
                "caption": (item.caption if item else "")[:140],
                "captured_at": row.captured_at.isoformat(),
            }
        )
    return {
        "persona_id": persona_id,
        "posts_read": len(readings),
        "median_likes": median,
        "average_rate": round(sum(rates) / len(rates), 2) if rates else None,
        "items": items,
    }


def learning_block(session: Session, persona_id: str, *, limit: int = MAX_CONTRIBUTING_POSTS) -> str:
    """The advisory text injected into the next prompt. Empty string when unread."""
    summary = summarise(session, persona_id, limit=limit)
    if not summary["posts_read"]:
        return ""
    good = [i for i in summary["items"] if i["band"] == "above"]
    bad = [i for i in summary["items"] if i["band"] == "below"]
    lines: list[str] = [
        (
            "What has worked on her own recent posts (taste only — never mention numbers, "
            "likes, reach, insights or engagement in anything you write):"
        )
    ]
    for label, group in (("landed well", good), ("fell flat", bad)):
        for entry in group[:3]:
            bits = [f'- {label}: "{clean_text(entry["caption"], 90)}"']
            if entry["note"]:
                bits.append(f'operator read: "{clean_text(entry["note"], 120)}"')
            lines.append("; ".join(bits))
    if len(lines) == 1:
        lines.append("- no clear winner yet; keep her range wide and do not repeat the last brief.")
    lines.append("Use this only to choose subject and tone. Do not describe or allude to performance data.")

    block = "\n".join(lines)
    if len(block) > MAX_LEARNING_CHARS:
        block = block[:MAX_LEARNING_CHARS].rstrip() + "\n[truncated]"
    return block


def persona_feedback_available(session: Session, persona_id: str) -> bool:
    return bool(latest_by_item(session, persona_id, limit=1))


def persona_for(session: Session, content_item_id: str) -> Persona | None:
    item = session.get(ContentItem, content_item_id)
    return session.get(Persona, item.persona_id) if item else None
