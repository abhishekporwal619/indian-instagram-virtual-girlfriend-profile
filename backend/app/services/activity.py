"""Activity feed: recent audit rows + persona mapping."""

from __future__ import annotations
from datetime import datetime, timezone
from sqlmodel import Session, select
from ..models import AuditLog, Persona, ContentItem, AccountCredential, ApprovalQueue
from typing import Any


def activity(session: Session, limit: int = 50, persona_slug: str | None = None) -> list[dict]:
    """Return recent audit log rows, enriched with persona name/handle.
    
    Properly resolves persona via joins on subject_id, and honors the persona_slug filter.
    """
    rows = session.exec(select(AuditLog)).all()
    out = []
    
    for row in rows[-limit:]:
        persona = None
        subject_type = row.subject_type
        
        # Resolve persona based on subject_type
        if subject_type == "persona":
            persona = session.exec(select(Persona).where(Persona.id == row.subject_id)).first()
        elif subject_type == "content_item":
            # Use select with explicit columns to avoid detail column
            item = session.exec(
                select(ContentItem.id, ContentItem.persona_id, ContentItem.kind, ContentItem.status,
                    ContentItem.payload_path, ContentItem.caption, ContentItem.disclosure,
                    ContentItem.seed, ContentItem.full_prompt, ContentItem.model_hash,
                    ContentItem.consistency_score, ContentItem.dedupe_phash, ContentItem.c2pa_path,
                    ContentItem.published_as, ContentItem.created_at, ContentItem.updated_at,
                    ContentItem.status_changed_at
                ).where(ContentItem.id == row.subject_id)
            ).first()
            if item:
                persona = session.exec(select(Persona).where(Persona.id == item.persona_id)).first()
        elif subject_type == "account_credential":
            cred = session.exec(select(AccountCredential).where(AccountCredential.id == row.subject_id)).first()
            if cred:
                persona = session.exec(select(Persona).where(Persona.id == cred.persona_id)).first()
        elif subject_type == "approval_queue":
            queue = session.exec(select(ApprovalQueue).where(ApprovalQueue.id == row.subject_id)).first()
            if queue:
                # Use select with explicit columns to avoid detail column
                item = session.exec(
                    select(ContentItem.id, ContentItem.persona_id, ContentItem.kind, ContentItem.status,
                        ContentItem.payload_path, ContentItem.caption, ContentItem.disclosure,
                        ContentItem.seed, ContentItem.full_prompt, ContentItem.model_hash,
                        ContentItem.consistency_score, ContentItem.dedupe_phash, ContentItem.c2pa_path,
                        ContentItem.published_as, ContentItem.created_at, ContentItem.updated_at,
                        ContentItem.status_changed_at
                    ).where(ContentItem.id == queue.content_item_id)
                ).first()
                if item:
                    persona = session.exec(select(Persona).where(Persona.id == item.persona_id)).first()
        elif subject_type == "system" or subject_type == "kill_switch":
            # System-level actions don't have a persona
            pass
        elif subject_type == "credential_verify" or subject_type == "credential_revoke":
            # These are audit actions on credentials, try to find associated persona
            try:
                cred = session.exec(select(AccountCredential).where(AccountCredential.id == row.subject_id)).first()
                if cred:
                    persona = session.exec(select(Persona).where(Persona.id == cred.persona_id)).first()
            except:
                pass
        
        # Apply slug filter if requested
        if persona and persona_slug and persona.slug != persona_slug:
            persona = None
        
        # Build output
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
