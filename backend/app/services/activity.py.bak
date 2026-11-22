"""Activity feed: recent audit rows + persona mapping."""

from __future__ import annotations
from datetime import datetime, timezone
from sqlmodel import Session, select, desc
from ..models import AuditLog, Persona, ContentItem, AccountCredential, ApprovalQueue
from typing import Any


def activity(session: Session, limit: int = 50, persona_slug: str | None = None) -> list[dict]:
    """Return recent audit log rows, enriched with persona name/handle."""
    rows = session.exec(select(AuditLog)).all()
    out = []
    
    for row in rows[-limit:]:
        persona = None
        # Check subject type and resolve persona
        if row.subject_type == "persona":
            persona = session.exec(select(Persona).where(Persona.id == row.subject_id)).first()
        elif row.subject_type == "content_item":
            item = session.exec(select(ContentItem).where(ContentItem.id == row.subject_id)).first()
            if item:
                persona = session.exec(select(Persona).where(Persona.id == item.persona_id)).first()
        elif row.subject_type == "account_credential":
            cred = session.exec(select(AccountCredential).where(AccountCredential.id == row.subject_id)).first()
            if cred:
                persona = session.exec(select(Persona).where(Persona.id == cred.persona_id)).first()
        elif row.subject_type == "approval_queue":
            queue = session.exec(select(ApprovalQueue).where(ApprovalQueue.id == row.subject_id)).first()
            if queue:
                item = session.exec(select(ContentItem).where(ContentItem.id == queue.content_item_id)).first()
                if item:
                    persona = session.exec(select(Persona).where(Persona.id == item.persona_id)).first()

        # Apply slug filter: rows for other personas must be excluded, not
        # merely relabelled with persona=None.
        if persona_slug and (not persona or persona.slug != persona_slug):
            continue

        if persona:
            out.append({
                "id": row.id,
                "ts": row.ts.isoformat(),
                "actor": row.actor,
                "action": row.action,
                "subject_type": row.subject_type,
                "subject_id": row.subject_id[:16] + "..." if row.subject_id else "",
                "payload_hash": row.payload_hash[:16] + "...",
                "persona": persona.slug,
                "persona_name": persona.display_name,
                "persona_handle": persona.account_handle,
                "detail": row.detail,
            })
        else:
            out.append({
                "id": row.id,
                "ts": row.ts.isoformat(),
                "actor": row.actor,
                "action": row.action,
                "subject_type": row.subject_type,
                "subject_id": row.subject_id[:16] + "..." if row.subject_id else "",
                "payload_hash": row.payload_hash[:16] + "...",
                "persona": None,
                "persona_name": None,
                "persona_handle": None,
                "detail": row.detail,
            })
            
    return out
