"""Human approval gate (GUARDRAILS H4/S6; docs/ARCHITECTURE.md section 4.3 invariant 1, 2).

Only ``actor="user"`` may decide. Approving requires the disclosure flag to be set.
There is deliberately **no auto-approve code path** anywhere in the codebase.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlmodel import Session, desc, select

from ..audit import append_audit
from ..models import (
    ApprovalQueue,
    ContentItem,
    Persona,
)
from . import guardrails


class ApprovalError(RuntimeError):
    pass


def pending_items(session: Session, persona_slug: str | None = None) -> list[dict]:
    from datetime import datetime

    q = (
        select(ContentItem, ApprovalQueue)
        .join(ApprovalQueue, ApprovalQueue.content_item_id == ContentItem.id)
        .where(ApprovalQueue.status == "pending")
        .order_by(desc(ApprovalQueue.requested_at))
    )
    rows = session.exec(q).all()
    out = []
    now = datetime.now(UTC)
    for item, queue in rows:
        # Always resolve the persona: the payload exposes persona_slug even when no
        # filter was requested. Resolving it only inside the filter branch left
        # `persona` unbound for the common /approval-queue (no filter) call.
        persona = session.get(Persona, item.persona_id)
        if persona_slug and (not persona or persona.slug != persona_slug):
            continue
        # Compute expiry info
        expires_at = queue.expires_at
        expired = expires_at is not None and now > expires_at
        remaining_seconds = max(0, int((expires_at - now).total_seconds())) if expires_at else None
        out.append({
            "content_item_id": item.id,
            "queue_id": queue.id,
            "persona_id": item.persona_id,
            "persona_slug": persona.slug if persona else None,
            "kind": item.kind,
            "status": item.status,
            "caption": item.caption,
            "consistency_score": item.consistency_score,
            "disclosure": item.disclosure,
            "disclosure_label_path": item.disclosure_label_path,
            "payload_path": item.payload_path,
            "requested_at": queue.requested_at.isoformat(),
            "expires_at": expires_at.isoformat() if expires_at else None,
            "expired": expired,
            "remaining_seconds": remaining_seconds,
        })
    return out


def _latest_pending(session: Session, content_item_id: str) -> ApprovalQueue | None:
    return session.exec(
        select(ApprovalQueue)
        .where(ApprovalQueue.content_item_id == content_item_id,
               ApprovalQueue.status == "pending")
        .order_by(desc(ApprovalQueue.requested_at))
    ).first()


def is_staging(item: ContentItem) -> bool:
    """True for Blender scene-composition renders (R10): staging, never persona media.

    Two shapes exist. Current renders set ``staging_only``; renders written before that
    key was added carry only their provenance (``source: "blender"`` / a ``raw_render``
    path). Reading provenance as well is what keeps the R10 guard closed on the older
    rows — with ``staging_only`` alone they read as ordinary persona media and would
    become approvable and publishable.
    """
    detail = item.detail
    if isinstance(detail, str):
        try:
            detail = json.loads(detail)
        except (TypeError, ValueError):
            return False
    if not isinstance(detail, dict):
        return False
    if detail.get("staging_only"):
        return True
    return detail.get("source") == "blender" or bool(detail.get("raw_render"))


def decide(session: Session, content_item_id: str, decision: str, *,
           note: str = "", actor: str = "user", batch_id: str | None = None) -> ContentItem:
    if actor != "user":
        raise ApprovalError("only the human user may approve or reject (H4)")
    if decision not in {"approve", "reject"}:
        raise ApprovalError(f"invalid decision {decision!r}")

    item = session.get(ContentItem, content_item_id)
    if not item:
        raise ApprovalError(f"unknown content item {content_item_id!r}")
    if decision == "approve" and is_staging(item):
        raise ApprovalError(
            "Blender renders are staging-only (R10); they cannot be approved as persona media. "
            "Use an image-generation draft instead."
        )
    if item.status not in {"draft", "approved"}:
        raise ApprovalError(f"content item is {item.status!r}; only draft/approved can be decided")
    if decision == "approve" and not item.disclosure:
        raise ApprovalError("cannot approve: AI disclosure is not set (H3)")

    # A superseded version cannot be approved: once an item has been edited, only
    # the latest version in its edit lineage is actionable (ST-15 Phase 3).
    newer = None
    if decision == "approve":
        newer = session.exec(
            select(ContentItem).where(ContentItem.edited_from_id == content_item_id)
        ).first()
    if newer:
        raise ApprovalError(
            f"cannot approve: content item {content_item_id!r} has been superseded "
            f"by a newer edit ({newer.id}); approve the latest version instead"
        )

    queue = _latest_pending(session, content_item_id)
    if not queue:
        raise ApprovalError("no pending approval row for this content item")
    # An unreviewed draft is only actionable for a bounded window (ARCHITECTURE section 4.2). Past it,
    # the decision must be refused rather than silently accepted: stale approvals are how a
    # queued item ends up published long after anyone looked at it.
    if queue.expires_at and datetime.now(UTC) > queue.expires_at:
        raise ApprovalError(
            f"approval request expired at {queue.expires_at.isoformat()}; regenerate the draft"
        )

    now = datetime.now(UTC)
    queue.status = "approved" if decision == "approve" else "rejected"
    queue.decided_by = actor
    queue.decided_at = now
    queue.decision_note = note
    if batch_id:
        queue.batch_id = batch_id

    item.status = "approved" if decision == "approve" else "rejected"
    item.status_changed_at = now
    if decision == "reject":
        # The note the operator typed is the most authoritative reason there is, and it
        # was being kept only on the queue row, where the Content view cannot read it.
        # Merge it into the item's detail so the rejection explains itself; anything the
        # content gate already recorded stays put.
        detail = dict(item.detail or {})
        if note.strip():
            detail["reason"] = note.strip()
            item.detail = detail
    session.add(item)
    session.add(queue)
    session.flush()

    append_audit(session, actor=actor, action=decision, subject_type="content_item",
                 subject_id=item.id,
                 payload={"queue_id": queue.id, "kind": item.kind, "note": note},
                 detail={"batch_id": batch_id, "disclosure": item.disclosure})
    return item


def batch_decide(session: Session, content_item_ids: list[str], decision: str, *,
                 note: str = "", actor: str = "user") -> dict:
    """Batch-approve/reject. This is the intended minimum-interference mode (H4)."""
    batch_id = f"batch-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"
    results = {"batch_id": batch_id, "approved": [], "rejected": [], "errors": []}
    for cid in content_item_ids:
        try:
            item = decide(session, cid, decision, note=note, actor=actor, batch_id=batch_id)
            results["approved" if decision == "approve" else "rejected"].append(item.id)
        except ApprovalError as exc:
            results["errors"].append({"content_item_id": cid, "error": str(exc)})
    append_audit(session, actor=actor, action=f"batch_{decision}", subject_type="approval_queue",
                 subject_id=batch_id, payload={"count": len(content_item_ids), "note": note})
    return results


def assert_publishable(
        session: Session, content_item_id: str) -> tuple[ContentItem, ApprovalQueue | None]:
    """The single choke point that enforces 'no published without approved'.

    With the owner-authorized override off (docs/GUARDRAILS.md section 4a) the approval
    queue and disclosure checks are skipped, but this function is still called by
    an explicit publish action — there is no automatic publish path.
    """
    item = session.get(ContentItem, content_item_id)
    if not item:
        raise ApprovalError(f"unknown content item {content_item_id!r}")
    if is_staging(item):
        raise ApprovalError("Blender renders are staging-only (R10) and cannot be published")
    if not guardrails.require_approval():
        if item.status not in {"draft", "approved"}:
            raise ApprovalError(f"content item status is {item.status!r}, not publishable")
        return item, None
    if item.status != "approved":
        raise ApprovalError(f"content item status is {item.status!r}, not 'approved'")
    if not item.disclosure:
        raise ApprovalError("content item has no AI disclosure (H3)")
    queue = session.exec(
        select(ApprovalQueue)
        .where(ApprovalQueue.content_item_id == item.id,
               ApprovalQueue.status == "approved",
               ApprovalQueue.decided_by == "user")
        .order_by(desc(ApprovalQueue.decided_at))
    ).first()
    if not queue:
        raise ApprovalError("no approved ApprovalQueue row decided by 'user' (H4)")
    return item, queue
