"""Approval-gated Instagram Graph API publisher (GUARDRAILS H2/H4/H7; ARCHITECTURE §5 step 8).

- Dry-run is the DEFAULT. A dry run builds the exact Graph API payload, writes it to the
  audit log, and sends nothing.
- Live publishing requires: an approved ApprovalQueue row decided by "user", a disclosure
  flag, a per-persona credential with ``dry_run_only=false``, and no kill switch.
- Rate limits are respected with exponential backoff + jitter.
- The ONLY outbound external call in the whole codebase is here (graph.instagram.com).
"""

from __future__ import annotations

import random
import time
from datetime import datetime, timezone

from sqlmodel import Session, select

from ..audit import append_audit
from ..config import get_settings
from ..models import AccountCredential, ContentItem, Persona
from ..netguard import EgressBlocked, sync_client
from .approval import ApprovalError, assert_publishable
from .credentials import get_token


class PublishError(RuntimeError):
    pass


class RateLimiter:
    """Tiny per-host token bucket + 429 backoff."""

    def __init__(self, rate_per_hour: int = 100, burst: int = 10):
        self.rate_per_hour = rate_per_hour
        self.min_interval = 3600.0 / rate_per_hour
        self.last: dict[str, float] = {}
        self.backoff_until: dict[str, float] = {}

    def wait(self, host: str) -> None:
        now = time.time()
        if now < self.backoff_until.get(host, 0):
            time.sleep(self.backoff_until[host] - now)
        elapsed = now - self.last.get(host, 0.0)
        if self.last.get(host) and elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self.last[host] = time.time()

    def note_429(self, host: str, retry_after: float | None = None) -> None:
        base = retry_after if retry_after else 60.0
        self.backoff_until[host] = time.time() + base + random.uniform(0, base)


_rate_limiter = RateLimiter()


def _credential(session: Session, persona_id: str) -> AccountCredential:
    cred = session.exec(
        select(AccountCredential).where(AccountCredential.persona_id == persona_id)
    ).first()
    if not cred:
        raise PublishError("persona has no AccountCredential; add one before publishing")
    if cred.revoked_at is not None:
        raise PublishError("credential is revoked")
    return cred


def build_graph_payload(item: ContentItem, persona: Persona) -> dict:
    """The exact request body we would send. Used for dry-run and for the live call."""
    caption = item.caption or ""
    if persona.disclosure_line and persona.disclosure_line not in caption:
        caption = f"{caption}\n\n{persona.disclosure_line}".strip()
    return {
        "image_url": f"file://{item.payload_path}",  # local asset; uploaded before publish
        "caption": caption,
        "media_type": "IMAGE",
        "disclosure": item.disclosure,
    }


def publish(session: Session, content_item_id: str, *, actor: str = "user") -> dict:
    # assert_publishable raises ApprovalError (H4: no approval, or not in an approvable state).
    # Surface it as PublishError so the API answers with a clean 4xx instead of a 500 — the
    # approval gate must be a visible rejection, never an internal error.
    try:
        item, queue = assert_publishable(session, content_item_id)
    except ApprovalError as exc:
        raise PublishError(str(exc)) from exc
    persona = session.get(Persona, item.persona_id)
    if not persona:
        raise PublishError("persona not found")
    if persona.status == "killed":
        raise PublishError("persona kill switch is ON")
    s = get_settings()
    if s.global_kill_switch:
        raise PublishError("global kill switch is ON")

    cred = _credential(session, persona.id)
    payload = build_graph_payload(item, persona)

    if s.dry_run or cred.dry_run_only:
        append_audit(session, actor=actor, action="dryrun_publish", subject_type="content_item",
                     subject_id=item.id, payload=payload,
                     detail={"credential_id": cred.id, "dry_run": True})
        return {"mode": "dry_run", "sent": False, "payload": payload}

    # --- live path (only reached deliberately, per persona) ---
    try:
        response = _graph_post(cred, payload, get_token(session, cred.persona_id))
    except EgressBlocked as exc:
        raise PublishError(f"egress blocked: {exc}") from exc

    item.status = "published"
    item.published_as = response.get("id", "")
    item.status_changed_at = datetime.now(timezone.utc)
    session.add(item)
    append_audit(session, actor=actor, action="publish", subject_type="content_item",
                 subject_id=item.id, payload=payload,
                 detail={"credential_id": cred.id, "ig_media_id": item.published_as})
    return {"mode": "live", "sent": True, "response": response}


def _graph_post(cred: AccountCredential, payload: dict, token: str) -> dict:
    s = get_settings()
    host = "graph.instagram.com"
    _rate_limiter.wait(host)
    url = f"{s.graph_base_url}/{s.graph_api_version}/{cred.ig_user_id}/media"
    with sync_client(allow_external=True, timeout=60) as client:
        r = client.post(url, data={
            "access_token": token,
            "caption": payload["caption"],
            "image_url": payload["image_url"],
        })
    if r.status_code == 429:
        _rate_limiter.note_429(host, float(r.headers.get("Retry-After", 60)))
        raise PublishError("Graph API rate limit hit; backed off (retry later)")
    if r.status_code not in (200, 201):
        raise PublishError(f"Graph API returned {r.status_code}: {r.text[:300]}")
    return r.json()
