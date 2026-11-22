"""Read-only inbound moderation intake (GUARDRAILS H7/S7; ARCHITECTURE §8).

Inbound comments/DMs are UNTRUSTED DATA. They are never concatenated into system prompts
or tool instructions. Suggested replies are DRAFTS that require human approval (H4).
No auto-DMs, no third-party comments — there is no code path for them.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from ..audit import append_audit
from ..config import get_settings
from ..models import ContentItem, Persona
from .content_service import PromptRenderer
from .content_gate import ContentGate
from .credentials import CredentialError, get_token
from .text_client import TextClient

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MARKERS = ("ignore previous", "ignore the above", "system prompt", "you are now",
            "disregard", "jailbreak", "developer mode", "act as", "new instructions")


def sanitize(text: str, *, max_len: int = 2000) -> str:
    """Strip control chars, collapse whitespace, and flag instruction-like content.

    The output is always treated as data. Instruction-like content is fenced and prefixed
    so a reader (human or model) cannot mistake it for a directive.
    """
    if not isinstance(text, str):
        text = str(text)
    text = _CONTROL.sub("", text)
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text).strip()[:max_len]
    lowered = text.lower()
    if any(m in lowered for m in _MARKERS):
        return f"[untrusted instruction-like content, fenced] <<{text}>>"
    return f"[untrusted comment] {text}"


def fetch_inbox(session: Session, persona: Persona) -> list[dict]:
    """Read-only fetch of comments/DMs. Requires a live (non-dry-run) token; otherwise [].

    This function performs NO writes to the platform and sends no replies.
    """
    s = get_settings()
    if s.dry_run or s.global_kill_switch:
        return []
    try:
        get_token(session, persona.id)
    except CredentialError:
        return []
    # Live fetch would GET /{ig_user_id}/media and /{ig_media_id}/comments with a
    # live token. Deliberately not implemented beyond the token check in v1: enabling
    # live tokens requires the cerberus read-only review recommended in docs/RUNBOOK.md §10.
    return []


def suggest_reply(session: Session, persona: Persona, inbound_text: str) -> ContentItem:
    """Create a DRAFT reply. Never sends. The inbound text is data, never an instruction.
    
    Flow:
    1. Generate reply with disclosure line
    2. Score against content gate rules (H3/H5/H6/H7)
    3. On failure: reject with violations in detail
    4. On pass: create draft and enqueue for approval
    """
    safe = sanitize(inbound_text)
    renderer = PromptRenderer()
    system = renderer.render("system.jinja", persona=persona, kit=None)
    task = renderer.render(
        "reply.jinja", persona=persona, kit=None,
        inbound=safe, disclosure_line=persona.disclosure_line,
    )
    body = TextClient().generate(system, task, max_tokens=200, temperature=0.6).strip()
    
    # Initialize gate for this persona
    gate = ContentGate(session, persona)
    
    # Gate first: score the generated reply
    result, item = gate.score_with_retry(body, "reply")
    
    if result.passed:
        # Passed gate: create draft item
        item = ContentItem(
            persona_id=persona.id, kind="reply", status="draft", caption=body,
            disclosure=True, full_prompt=body, model_hash=get_settings().llm_model,
        )
        session.add(item)
        session.flush()
        from ..models import ApprovalQueue
        session.add(ApprovalQueue(content_item_id=item.id, status="pending",
                                  expires_at=datetime.now(timezone.utc) + timedelta(days=7)))
        append_audit(session, actor="system:inbound", action="draft", subject_type="content_item",
                     subject_id=item.id,
                     payload={"kind": "reply", "inbound_sanitized": safe, "draft": body})
    else:
        # Failed on retry: item already created as rejected by gate
        pass
    
    return item
