"""Append-only, hash-chained audit log (docs/ARCHITECTURE.md §4.2 / §4.3 invariant 4).

Every state change writes one AuditLog row. Each row stores ``prev_row_hash`` (the previous
row's ``row_hash``) and its own ``row_hash`` = sha256 over the canonical field tuple. There is
no update/delete API; ``verify_chain()`` detects tampering.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, func, insert
from sqlmodel import Session, select

from .models import AuditLog


def _canonical(row: AuditLog) -> str:
    payload = {
        "id": row.id,
        "ts": row.ts.isoformat() if row.ts else None,
        "actor": row.actor,
        "action": row.action,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "payload_hash": row.payload_hash,
        "prev_row_hash": row.prev_row_hash,
        "detail": _stable(row.detail),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _stable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _stable(v) for k, v in sorted(obj.items())}
    if isinstance(obj, (list, tuple)):
        return [_stable(v) for v in obj]
    return obj


def _hash(canonical: str) -> str:
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def payload_hash(payload: dict | str | None) -> str:
    if payload is None:
        raw = ""
    elif isinstance(payload, str):
        raw = payload
    else:
        raw = json.dumps(_stable(payload), sort_keys=True, separators=(",", ":"), default=str)
    return _hash(raw)


def append_audit(
    session: Session,
    *,
    actor: str,
    action: str,
    subject_type: str = "",
    subject_id: str = "",
    payload: dict | str | None = None,
    detail: dict | None = None,
) -> AuditLog:
    """Append one audit row and return it. Commits are the caller's responsibility.

    The previous row's hash is resolved *inside* the INSERT (a scalar subquery), not by a
    separate SELECT. SQLite permits one writer at a time, so a standalone read-then-insert
    lets a second writer read the same ``prev_row_hash`` before the first commits and insert
    afterwards — two consecutive ids sharing a prev hash, which ``verify_chain()`` rejects.
    Folding the read into the INSERT makes the append atomic across threads and processes
    (docs/AUDIT_CHAIN_REVIEW.md finding #1).
    """
    prev_hash = (
        select(AuditLog.row_hash).order_by(desc(AuditLog.id)).limit(1).scalar_subquery()
    )
    stmt = (
        insert(AuditLog)
        .values(
            ts=datetime.now(timezone.utc),
            actor=actor,
            action=action,
            subject_type=subject_type,
            subject_id=subject_id,
            payload_hash=payload_hash(payload),
            prev_row_hash=func.coalesce(prev_hash, "GENESIS"),
            detail=detail or {},
            row_hash="",
        )
        .returning(AuditLog.id)
    )
    new_id = session.scalar(stmt)

    # row_hash covers the assigned id, so it can only be computed after the insert. It is
    # written in the same transaction, before any other writer can append (SQLite serialises
    # writers), so the chain stays intact.
    row = session.get(AuditLog, new_id)
    row.row_hash = _hash(_canonical(row))
    session.add(row)
    return row


def verify_chain(session: Session) -> tuple[bool, int, str | None]:
    """Return (ok, row_count, first_bad_id). A broken chain is a tamper signal."""
    rows = session.exec(select(AuditLog).order_by(AuditLog.id)).all()
    prev_hash = "GENESIS"
    for row in rows:
        if row.prev_row_hash != prev_hash:
            return False, len(rows), row.id
        if _hash(_canonical(row)) != row.row_hash:
            return False, len(rows), row.id
        prev_hash = row.row_hash
    return True, len(rows), None
