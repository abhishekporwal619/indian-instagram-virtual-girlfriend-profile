"""Monitored browser lane and the serial post cycle.

GUARDRAILS H2, as amended on 2026-11-30 (docs/DECISION_C1_C4.md), forbids *unattended*
browser automation and permits exactly one monitored lane. The lane is legal only while all
four clauses hold:

1. one *already-approved* draft at a time — no queue, no batch, no look-ahead;
2. an operator is watching — a live session whose heartbeat is fresh, never inferred;
3. an explicit, single-use confirmation exists for *this* send — never a standing "auto" flag;
4. nothing beyond that draft is touched, and the lane stops when the operator stops.

``guarded_send`` is the only function that runs a browser send, and it refuses unless every
clause is satisfied. The refusals are the product: a caller that forgets one gets an error,
not a publish.

Nothing here talks to a browser or to Instagram. It is the gate in front of that code
(``backend/app/services/browser_publish.py``, added in the next step) and it stays inert while
``STUDIO_BROWSER_ENABLED`` is false, which is the default.
"""

from __future__ import annotations

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session, select

from ..audit import append_audit
from ..config import Settings, get_settings
from ..models import ApprovalQueue, AuditLog, ContentItem
from . import guardrails

#: C1 = C, serial: exactly one post per cycle. Not configurable — a value above one would
#: contradict the signed decision, so the constant is the rule.
MAX_POSTS_PER_CYCLE = 1

#: A lane session whose last heartbeat is older than this is treated as unattended.
DEFAULT_OPERATOR_IDLE_TIMEOUT_S = 90.0

#: How long a confirmation stays valid before the operator must look again and re-confirm.
DEFAULT_CONFIRMATION_TTL_S = 120.0

#: Only an approved, labelled draft may enter the lane.
LANE_ENTRY_STATUS = "approved"


class LaneRefused(RuntimeError):
    """A guard clause in GUARDRAILS H2 said no. Carries a machine-readable ``code``."""

    def __init__(self, message: str, *, code: str = "lane_refused") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class _OperatorSession:
    id: str
    operator: str
    started_at: datetime
    last_beat: datetime
    ended_at: datetime | None = None
    sends: list[str] = field(default_factory=list)


@dataclass
class _PendingConfirmation:
    token: str
    session_id: str
    content_item_id: str
    confirmed_at: datetime
    expires_at: datetime
    actor: str


_lock = threading.RLock()
_sessions: dict[str, _OperatorSession] = {}
_confirmations: dict[str, _PendingConfirmation] = {}


def reset() -> None:
    """Drop every in-memory session and confirmation. Tests only."""
    with _lock:
        _sessions.clear()
        _confirmations.clear()


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(UTC)


def _settings(settings: Settings | None) -> Settings:
    return settings or get_settings()


def _cfg(settings: Settings | None) -> tuple[bool, float, float]:
    s = _settings(settings)
    return (
        bool(getattr(s, "browser_enabled", False)),
        float(getattr(s, "operator_idle_timeout_s", DEFAULT_OPERATOR_IDLE_TIMEOUT_S)),
        float(getattr(s, "lane_confirmation_ttl_s", DEFAULT_CONFIRMATION_TTL_S)),
    )


# --------------------------------------------------------------------------- operator presence


def begin_session(operator: str, *, settings: Settings | None = None,
                  now: datetime | None = None) -> str:
    """Open a watched lane session. Refuses when the lane is off or the studio is halted."""
    enabled, _, _ = _cfg(settings)
    if not enabled:
        raise LaneRefused(
            "the monitored browser lane is off (STUDIO_BROWSER_ENABLED=false, GUARDRAILS H2). "
            "Nothing can be driven until the owner enables it.",
            code="lane_disabled",
        )
    if guardrails.halted(settings):
        raise LaneRefused(
            "the global kill switch is on, so no lane session can open (GUARDRAILS H2).",
            code="halted",
        )
    if not (operator or "").strip():
        raise LaneRefused(
            "a lane session must name the operator who is watching it — an anonymous or "
            "'system' operator is unattended automation in disguise (GUARDRAILS H2).",
            code="operator_required",
        )
    ts = _now(now)
    session_id = f"lane_{secrets.token_hex(8)}"
    with _lock:
        _sessions[session_id] = _OperatorSession(
            id=session_id, operator=operator.strip(), started_at=ts, last_beat=ts
        )
    return session_id


def heartbeat(session_id: str, *, now: datetime | None = None) -> None:
    """Record that the operator is still watching. Without this the lane goes cold."""
    with _lock:
        sess = _sessions.get(session_id)
        if sess is None or sess.ended_at is not None:
            raise LaneRefused(
                "no live operator session to heartbeat (GUARDRAILS H2: the operator must be "
                "present, and presence is never inferred).",
                code="operator_absent",
            )
        sess.last_beat = _now(now)


def end_session(session_id: str, *, now: datetime | None = None) -> None:
    """The operator stopped. Everything pending for this session dies with it."""
    ts = _now(now)
    with _lock:
        sess = _sessions.get(session_id)
        if sess is not None:
            sess.ended_at = ts
        for token, conf in list(_confirmations.items()):
            if conf.session_id == session_id:
                del _confirmations[token]


def operator_present(session_id: str | None, *, settings: Settings | None = None,
                     now: datetime | None = None) -> bool:
    _, idle_timeout, _ = _cfg(settings)
    if not session_id:
        return False
    with _lock:
        sess = _sessions.get(session_id)
        if sess is None or sess.ended_at is not None:
            return False
        return (_now(now) - sess.last_beat).total_seconds() <= idle_timeout


def assert_operator_present(session_id: str | None, *, settings: Settings | None = None,
                            now: datetime | None = None) -> _OperatorSession:
    _, idle_timeout, _ = _cfg(settings)
    if not session_id:
        raise LaneRefused(
            "no operator session: the monitored lane cannot run unattended (GUARDRAILS H2).",
            code="operator_absent",
        )
    with _lock:
        sess = _sessions.get(session_id)
        if sess is None:
            raise LaneRefused(
                "unknown operator session; presence is never inferred (GUARDRAILS H2).",
                code="operator_absent",
            )
        if sess.ended_at is not None:
            raise LaneRefused(
                "the operator ended this session; the lane stops when the operator stops "
                "(GUARDRAILS H2).",
                code="operator_absent",
            )
        age = (_now(now) - sess.last_beat).total_seconds()
        if age > idle_timeout:
            raise LaneRefused(
                f"operator heartbeat is {age:.0f}s old (limit {idle_timeout:.0f}s): this is "
                "unattended browser automation, which GUARDRAILS H2 forbids.",
                code="operator_stale",
            )
        return sess


# ------------------------------------------------------------------------ per-send confirmation


def confirmation_row_count(session: Session, content_item_id: str) -> int:
    """How many confirmation rows exist for this item. Zero means nobody looked."""
    rows = session.exec(
        select(AuditLog)
        .where(AuditLog.action == "lane_send_confirmed")
        .where(AuditLog.subject_type == "content_item")
        .where(AuditLog.subject_id == content_item_id)
    ).all()
    return len(rows)


def confirm_send(session: Session, *, session_id: str, content_item_id: str,
                 actor: str = "user", settings: Settings | None = None,
                 now: datetime | None = None, ttl_s: float | None = None) -> dict[str, Any]:
    """Record the operator looking at *this* draft and confirming *this* send.

    Writes an audit row (the durable proof the operator saw it) and returns a single-use
    token. The token is a formality — the audit row is the record.
    """
    sess = assert_operator_present(session_id, settings=settings, now=now)
    enabled, _, default_ttl = _cfg(settings)
    if not enabled:
        raise LaneRefused(
            "the monitored browser lane is off (STUDIO_BROWSER_ENABLED=false, GUARDRAILS H2).",
            code="lane_disabled",
        )

    item = session.get(ContentItem, content_item_id)
    if item is None:
        raise LaneRefused(f"no content item {content_item_id!r} to confirm.", code="unknown_item")
    if item.status != LANE_ENTRY_STATUS:
        raise LaneRefused(
            f"item {content_item_id} is {item.status!r}, not {LANE_ENTRY_STATUS!r}: only an "
            "already-approved draft may enter the lane (GUARDRAILS H2, clause 1).",
            code="not_approved",
        )
    if not item.disclosure:
        raise LaneRefused(
            f"item {content_item_id} carries no AI disclosure label; it cannot be sent "
            "(GUARDRAILS H4).",
            code="unlabelled",
        )

    ts = _now(now)
    expires = ts + timedelta(seconds=float(ttl_s if ttl_s is not None else default_ttl))
    token = secrets.token_urlsafe(18)

    with _lock:
        for conf in _confirmations.values():
            if conf.session_id == session_id and conf.content_item_id != content_item_id:
                raise LaneRefused(
                    "this session already holds a confirmation for a different draft; the lane "
                    "carries one already-approved draft at a time (GUARDRAILS H2, clause 1).",
                    code="one_draft_at_a_time",
                )
        _confirmations[token] = _PendingConfirmation(
            token=token, session_id=session_id, content_item_id=content_item_id,
            confirmed_at=ts, expires_at=expires, actor=actor,
        )

    append_audit(
        session, actor=actor, action="lane_send_confirmed",
        subject_type="content_item", subject_id=content_item_id,
        payload={"session_id": session_id, "token": token, "expires_at": expires.isoformat(),
                 "operator": sess.operator},
        detail={"operator": sess.operator, "session_id": session_id,
                "expires_at": expires.isoformat()},
    )
    session.commit()
    return {"token": token, "content_item_id": content_item_id, "session_id": session_id,
            "expires_at": expires.isoformat(), "operator": sess.operator}


def assert_confirmed(session: Session, *, session_id: str, content_item_id: str, token: str,
                     settings: Settings | None = None, now: datetime | None = None) -> None:
    """The send gate. No token, no expiry, or no audit row means no send."""
    with _lock:
        conf = _confirmations.get(token)
        snapshot = conf
    if snapshot is None:
        raise LaneRefused(
            "no per-send confirmation for this item: GUARDRAILS H2 requires an explicit "
            "confirmation row before every send, never a standing switch.",
            code="unconfirmed",
        )
    if snapshot.content_item_id != content_item_id or snapshot.session_id != session_id:
        raise LaneRefused(
            "this confirmation is for a different draft or session; it does not unlock this "
            "send (GUARDRAILS H2, clause 4).",
            code="wrong_item",
        )
    if _now(now) > snapshot.expires_at:
        raise LaneRefused(
            "this confirmation has expired; the operator must look again and confirm afresh "
            "(GUARDRAILS H2, clause 2).",
            code="confirmation_expired",
        )
    if confirmation_row_count(session, content_item_id) == 0:
        raise LaneRefused(
            "no lane_send_confirmed audit row exists for this item; the confirmation must be "
            "recorded, not assumed (GUARDRAILS H2).",
            code="confirmation_not_recorded",
        )


def consume_confirmation(session: Session, *, session_id: str, content_item_id: str, token: str,
                         actor: str = "user", now: datetime | None = None) -> None:
    """Burn the confirmation. Second use is a refusal, by construction."""
    assert_confirmed(session, session_id=session_id, content_item_id=content_item_id, token=token,
                     now=now)
    with _lock:
        _confirmations.pop(token, None)
        sess = _sessions.get(session_id)
        if sess is not None:
            sess.sends.append(content_item_id)
    append_audit(
        session, actor=actor, action="lane_send_consumed",
        subject_type="content_item", subject_id=content_item_id,
        payload={"session_id": session_id, "token_digest": token[-6:]},
        detail={"session_id": session_id},
    )
    session.commit()


# ----------------------------------------------------------------------------- serial cycle


def cycle_blockers(session: Session, persona_id: str) -> list[dict[str, str]]:
    """Every post that occupies this persona's cycle.

    "In flight" means the owner still owes a decision (pending approval row) or the owner has
    approved something the lane has not sent yet. Either way C1 says the next post waits.
    """
    out: list[dict[str, str]] = []
    pending = session.exec(
        select(ApprovalQueue)
        .join(ContentItem, ContentItem.id == ApprovalQueue.content_item_id)
        .where(ContentItem.persona_id == persona_id)
        .where(ApprovalQueue.status == "pending")
    ).all()
    for row in pending:
        out.append({"content_item_id": row.content_item_id, "state": "awaiting_approval"})

    approved = session.exec(
        select(ContentItem)
        .where(ContentItem.persona_id == persona_id)
        .where(ContentItem.status == LANE_ENTRY_STATUS)
    ).all()
    for row in approved:
        out.append({"content_item_id": row.id, "state": "approved_not_sent"})
    return out


def post_in_flight(session: Session, persona_id: str) -> dict[str, str] | None:
    """The first post occupying this persona's cycle, if any (for status and messages)."""
    blockers = cycle_blockers(session, persona_id)
    return blockers[0] if blockers else None


def assert_single_post_cycle(session: Session, persona_id: str, *, allow: str | None = None) -> None:
    """C1 as signed: one post per cycle. Refuse to start another while one is open.

    ``allow`` names the one post under way — the lane may send that post and nothing else.
    Every other blocker still refuses, which is what keeps the rule from being bypassed by
    simply calling the funnel twice.
    """
    others = [b for b in cycle_blockers(session, persona_id) if b["content_item_id"] != allow]
    if others:
        held = others[0]
        raise LaneRefused(
            f"post {held['content_item_id']} is still {held['state']} for this persona. "
            "C1 is one post at a time: approve it, send it, wait — then the next one "
            "(docs/DECISION_C1_C4.md, amendment 1).",
            code="cycle_busy",
        )


# --------------------------------------------------------------------------- the one funnel


def guarded_send(session: Session, *, session_id: str, content_item_id: str, token: str,
                 send: Callable[[], Any], actor: str = "user",
                 settings: Settings | None = None, now: datetime | None = None) -> Any:
    """Run ``send`` only if the operator is watching and this exact send is confirmed.

    Every precondition is re-checked here rather than trusted from the caller: presence,
    approval status, the single-draft rule, the confirmation row, and the expiry. There is no
    keyword argument that skips them.
    """
    sess = assert_operator_present(session_id, settings=settings, now=now)
    enabled, _, _ = _cfg(settings)
    if not enabled:
        raise LaneRefused(
            "the monitored browser lane is off (STUDIO_BROWSER_ENABLED=false, GUARDRAILS H2).",
            code="lane_disabled",
        )
    item = session.get(ContentItem, content_item_id)
    if item is None:
        raise LaneRefused(f"no content item {content_item_id!r} to send.", code="unknown_item")
    if item.status != LANE_ENTRY_STATUS:
        raise LaneRefused(
            f"item {content_item_id} is {item.status!r}; the lane only carries already-approved "
            "drafts (GUARDRAILS H2, clause 1).",
            code="not_approved",
        )
    assert_confirmed(session, session_id=session_id, content_item_id=content_item_id,
                     token=token, settings=settings, now=now)
    assert_single_post_cycle(session, item.persona_id, allow=content_item_id)

    consume_confirmation(session, session_id=session_id, content_item_id=content_item_id,
                         token=token, actor=actor, now=now)
    append_audit(
        session, actor=actor, action="lane_send_attempt",
        subject_type="content_item", subject_id=content_item_id,
        payload={"session_id": session_id, "operator": sess.operator},
        detail={"operator": sess.operator},
    )
    session.commit()
    try:
        result = send()
    except Exception as exc:  # the failure is recorded; the lane does not retry blind
        append_audit(
            session, actor=actor, action="lane_send_failed",
            subject_type="content_item", subject_id=content_item_id,
            payload={"session_id": session_id, "error": str(exc)[:500]},
            detail={"error_type": type(exc).__name__},
        )
        session.commit()
        raise
    append_audit(
        session, actor=actor, action="lane_send_ok",
        subject_type="content_item", subject_id=content_item_id,
        payload={"session_id": session_id, "operator": sess.operator},
        detail={"operator": sess.operator},
    )
    session.commit()
    return result


# --------------------------------------------------------------------------------- status


def state(settings: Settings | None = None, *, now: datetime | None = None) -> dict[str, Any]:
    """Machine-readable lane status for the API and the dashboard."""
    enabled, idle_timeout, ttl = _cfg(settings)
    ts = _now(now)
    with _lock:
        sessions = [
            {
                "session_id": s.id,
                "operator": s.operator,
                "started_at": s.started_at.isoformat(),
                "last_beat": s.last_beat.isoformat(),
                "idle_s": round((ts - s.last_beat).total_seconds(), 1),
                "live": s.ended_at is None
                and (ts - s.last_beat).total_seconds() <= idle_timeout,
                "sends": len(s.sends),
            }
            for s in _sessions.values()
        ]
        pending = len(_confirmations)
    return {
        "enabled": enabled,
        "unattended_publish": False,
        "max_posts_per_cycle": MAX_POSTS_PER_CYCLE,
        "operator_idle_timeout_s": idle_timeout,
        "confirmation_ttl_s": ttl,
        "sessions": sessions,
        "pending_confirmations": pending,
    }