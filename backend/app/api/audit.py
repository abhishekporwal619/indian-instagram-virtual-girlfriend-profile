"""Audit explorer API — filtered query, chain verification and export (Phase 6, M-K).

Routes replace the two simple audit routes previously mounted from ``core.py``:
they keep the same verify contract but add filters and a downloadable export.
The hash-chain algorithm in ``app.audit`` is untouched.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from fastapi.responses import Response
from sqlalchemy import desc
from sqlmodel import Session, col, select

from ..audit import append_audit, verify_chain
from ..db import get_engine
from ..models import AuditLog, ContentItem, Persona

router = APIRouter(prefix="/api", tags=["audit"])


class AuditExportRequest(BaseModel):
    """Filters for an audit export. The export itself is appended to the log."""

    format: Literal["json", "csv"] = "json"
    action: str | None = None
    persona: str | None = None
    actor: str | None = None
    subject_type: str | None = None
    since: str | None = None
    until: str | None = None
    limit: int = Field(default=10000, ge=1, le=10000)


def _parse_ts(value: str, field: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, detail=f"Invalid '{field}' timestamp format: {value}")
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _row_ts(row: AuditLog) -> datetime:
    ts = row.ts
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _audit_out(row: AuditLog) -> dict:
    return {
        "id": row.id,
        "ts": row.ts.isoformat() if row.ts else None,
        "actor": row.actor,
        "action": row.action,
        "subject_type": row.subject_type,
        "subject_id": str(row.subject_id or ""),
        "payload_hash": row.payload_hash,
        "prev_row_hash": row.prev_row_hash,
        "row_hash": row.row_hash,
        "detail": row.detail or {},
    }


def _filtered_rows(
    session: Session,
    *,
    action: str | None,
    persona: str | None,
    actor: str | None,
    subject_type: str | None,
    since: str | None,
    until: str | None,
    limit: int,
    offset: int = 0,
) -> list[AuditLog]:
    """Apply all explorer filters. Persona is resolved through persona/content lineage."""
    rows = list(session.exec(select(AuditLog).order_by(desc(col(AuditLog.id)))).all())
    if action:
        rows = [r for r in rows if r.action == action]
    if actor:
        rows = [r for r in rows if r.actor == actor]
    if subject_type:
        rows = [r for r in rows if r.subject_type == subject_type]
    if since:
        since_dt = _parse_ts(since, "since")
        rows = [r for r in rows if _row_ts(r) >= since_dt]
    if until:
        until_dt = _parse_ts(until, "until")
        rows = [r for r in rows if _row_ts(r) <= until_dt]
    if persona:
        p = session.exec(select(Persona).where(Persona.slug == persona)).first()
        if p is None:
            return []
        persona_ids = {str(p.id)}
        content_ids = {
            str(c.id) for c in session.exec(
                select(ContentItem).where(ContentItem.persona_id == p.id)
            ).all()
        }

        def belongs(r: AuditLog) -> bool:
            if r.subject_type == "persona":
                return str(r.subject_id) in persona_ids
            if r.subject_type == "content_item":
                return str(r.subject_id) in content_ids
            detail = r.detail or {}
            return str(detail.get("persona_slug") or detail.get("persona") or "") == persona

        rows = [r for r in rows if belongs(r)]
    return rows[offset:offset + limit]


@router.get("/audit")
def audit_list(
    action: str | None = Query(None),
    persona: str | None = Query(None),
    actor: str | None = Query(None),
    subject_type: str | None = Query(None),
    since: str | None = Query(None),
    until: str | None = Query(None),
    limit: int = Query(200, ge=1, le=10000),
    offset: int = Query(0, ge=0),
) -> list[dict]:
    with Session(get_engine()) as session:
        rows = _filtered_rows(
            session, action=action, persona=persona, actor=actor,
            subject_type=subject_type, since=since, until=until,
            limit=limit, offset=offset,
        )
        return [_audit_out(r) for r in rows]


@router.post("/audit/export")
def audit_export(body: AuditExportRequest):
    """Export the filtered rows as a download. The export writes its own audit row."""
    filters = body.model_dump(exclude={"format"})
    with Session(get_engine()) as session:
        rows = _filtered_rows(
            session, action=filters["action"], persona=filters["persona"],
            actor=filters["actor"], subject_type=filters["subject_type"],
            since=filters["since"], until=filters["until"],
            limit=filters["limit"],
        )
        payload = [_audit_out(r) for r in rows]
        append_audit(
            session,
            actor="system:audit-export",
            action="audit_export",
            subject_type="system",
            subject_id="audit",
            payload={"format": body.format, "filters": filters, "row_count": len(payload)},
            detail={"format": body.format, "exported_rows": len(payload), "filters": filters},
        )
        session.commit()

    filename = f"audit-export.{'json' if body.format == 'json' else 'csv'}"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    if body.format == "json":
        return Response(
            content=json.dumps(payload, indent=2, ensure_ascii=False),
            media_type="application/json",
            headers=headers,
        )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "id", "ts", "actor", "action", "subject_type", "subject_id",
        "payload_hash", "prev_row_hash", "row_hash", "detail_json",
    ])
    for row in payload:
        writer.writerow([
            row["id"], row["ts"] or "", row["actor"], row["action"],
            row["subject_type"], row["subject_id"], row["payload_hash"],
            row["prev_row_hash"], row["row_hash"],
            json.dumps(row["detail"], sort_keys=True, ensure_ascii=False),
        ])
    return Response(content=output.getvalue(), media_type="text/csv", headers=headers)


@router.get("/audit/verify")
def audit_verify() -> dict:
    """Read-only chain check. Algorithm lives in app.audit and is unchanged."""
    with Session(get_engine()) as session:
        ok, count, bad = verify_chain(session)
    return {"ok": ok, "rows": count, "first_bad_id": bad}
