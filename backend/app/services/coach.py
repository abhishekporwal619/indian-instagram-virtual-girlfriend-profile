"""Guidance engine: turns studio data into recommendations. Never acts autonomously."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlmodel import Session, select

from ..models import (
    AccountCredential,
    ApprovalQueue,
    ContentItem,
    Persona,
)


def guidance(session: Session) -> list[dict]:
    """Return a list of guidance items sorted by urgency."""
    rules = []

    # Killed personas
    personas = session.exec(select(Persona).where(Persona.status == "killed")).all()
    for p in personas:
        rules.append({
            "level": "action",
            "scope": p.slug,
            "title": "Persona is killed",
            "detail": f"Persona {p.slug} has status=killed. Generation, scheduling, and publishing are halted for this lane.",
            "action": {"label": "Revive", "kind": "kill_switch", "slug": p.slug}
        })

    # No credential
    for p in session.exec(select(Persona)).all():
        cred = session.exec(
            select(AccountCredential).where(AccountCredential.persona_id == p.id)
        ).first()
        if not cred:
            rules.append({
                "level": "action",
                "scope": p.slug,
                "title": "No Instagram credential",
                "detail": f"No AccountCredential exists for {p.slug}. Cannot publish or fetch inbound.",
                "action": {"label": "Connect account", "kind": "credential_store", "slug": p.slug}
            })
        elif cred.revoked_at is not None:
            rules.append({
                "level": "action",
                "scope": p.slug,
                "title": "Credential revoked",
                "detail": f"Credential for {p.slug} was revoked at {cred.revoked_at.isoformat()}.",
                "action": {"label": "Re-connect", "kind": "credential_store", "slug": p.slug}
            })
        elif cred.dry_run_only and not p.disclosure_line:
            rules.append({
                "level": "info",
                "scope": p.slug,
                "title": "Dry-run mode only",
                "detail": f"Credential for {p.slug} is in dry-run mode (no live publishing).",
                "action": {"label": "Enable live", "kind": "set_live", "slug": p.slug}
            })

    # Pending approvals aging - handle schema compatibility
    pending = session.exec(
        select(ApprovalQueue).where(ApprovalQueue.status == "pending")
    ).all()
    item_ids = [q.content_item_id for q in pending]
    items_dict = {}
    if item_ids:
        # Use raw SQL to avoid loading the detail column which may not exist
        items_result = session.exec(
            select(
                ContentItem.id, ContentItem.persona_id, ContentItem.kind, ContentItem.status,
                ContentItem.payload_path, ContentItem.caption, ContentItem.disclosure,
                ContentItem.seed, ContentItem.full_prompt, ContentItem.model_hash,
                ContentItem.consistency_score, ContentItem.dedupe_phash, ContentItem.c2pa_path,
                ContentItem.published_as, ContentItem.created_at, ContentItem.updated_at,
                ContentItem.status_changed_at
            ).where(ContentItem.id.in_(item_ids))
        ).all()
        for item in items_result:
            items_dict[item.id] = item
    persona_ids = list({i.persona_id for i in items_dict.values()})
    personas_dict = {}
    if persona_ids:
        personas_result = session.exec(
            select(Persona).where(Persona.id.in_(persona_ids))
        ).all()
        for p in personas_result:
            personas_dict[p.id] = p
    now = datetime.now(UTC)
    for q in pending:
        item = items_dict.get(q.content_item_id)
        persona = personas_dict.get(item.persona_id) if item else None
        if not item or not persona:
            continue
        age = (now - q.requested_at).total_seconds() / 3600.0
        if age > 3:
            rules.append({
                "level": "warn",
                "scope": persona.slug,
                "title": "Aging approval",
                "detail": f"Draft {item.kind} has been pending for {age:.1f}h ({q.requested_at.isoformat()}).",
                "action": {"label": "Review", "kind": "approve_or_reject", "content_item_id": item.id}
            })
        if q.expires_at and now > q.expires_at:
            rules.append({
                "level": "action",
                "scope": persona.slug,
                "title": "Expired approval",
                "detail": f"Draft {item.kind} expired at {q.expires_at.isoformat()}; cannot decide, must regenerate.",
                "action": {"label": "Regenerate", "kind": "generate", "persona_slug": persona.slug, "item_kind": item.kind}
            })

    # Consistency mean low (excluding 0.0 rows from old bug; use mean of non-zero or mean > 0.01)
    # Use select() with explicit columns to avoid loading the detail column
    items = session.exec(
        select(
            ContentItem.id, ContentItem.consistency_score, ContentItem.status
        ).order_by(ContentItem.created_at.desc())
    ).all()
    scores = [i.consistency_score for i in items if i.consistency_score is not None and i.consistency_score > 0.01]
    if scores:
        mean = sum(scores) / len(scores)
        if mean < 0.62:
            rules.append({
                "level": "warn",
                "scope": "global",
                "title": "Consistency drift",
                "detail": f"Mean consistency score is {mean:.3f} (< 0.62 threshold). Identity drift may be occurring.",
                "action": {"label": "Re-run 12-shot matrix", "kind": "regenerate_refs"}
            })

    # No published content ever
    # Use select() with explicit columns to avoid loading the detail column
    published = session.exec(
        select(
            ContentItem.id, ContentItem.status
        ).where(ContentItem.status == "published")
    ).all()
    if not published:
        rules.append({
            "level": "info",
            "scope": "global",
            "title": "No published content yet",
            "detail": "Zero items have been published. Approve and publish drafts to start.",
            "action": {"label": "Approve & publish", "kind": "publish"}
        })

    # Scheduler status
    try:
        from ..services.scheduler import SchedulerService
        sched = SchedulerService()
        status = sched.status()
        if not status.get("running"):
            rules.append({
                "level": "info",
                "scope": "global",
                "title": "Scheduler not running",
                "detail": "The draft scheduler is not active. It will start automatically on backend startup.",
                "action": {"label": "Check startup", "kind": "startup"}
            })
    except Exception:
        pass

    # Dedupe near-identical warnings (e.g. five "pending 50.0h" items for one persona)
    # into one row with a count. See `_group_rules`.
    rules = _group_rules(rules)

    return sorted(rules, key=lambda r: {"action": 0, "warn": 1, "info": 2}.get(r["level"], 3))


def _group_rules(rules: list[dict]) -> list[dict]:
    """Collapse near-identical guidance rules into one row per (scope, title).

    Duplicates (e.g. five "pending 50.0h" rows for one persona) become a single
    row carrying ``count`` so the UI can show how many items were grouped. The
    oldest example is kept in the detail so the severity stays visible, and the
    first action target is kept for the Review button.
    """
    grouped: dict[tuple[str, str], dict] = {}
    for rule in rules:
        key = (rule.get("scope", ""), rule["title"])
        if key not in grouped:
            grouped[key] = dict(rule, count=1, _oldest=rule.get("detail", ""))
            continue
        existing = grouped[key]
        existing["count"] += 1
        # The aging rules emit descending ages, so the first detail is the oldest.
        if "pending for" in rule.get("detail", "") and "pending for" not in existing["_oldest"]:
            existing["_oldest"] = rule["detail"]
    out: list[dict] = []
    for rule in grouped.values():
        count = rule.pop("count")
        oldest = rule.pop("_oldest")
        if count > 1:
            rule["count"] = count
            rule["title"] = f"{rule['title']} ×{count}"
            rule["detail"] = f"{count} items · oldest: {oldest}"
        out.append(rule)
    return out
