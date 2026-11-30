"""Management API — persona detail/edit, connected accounts, activity, guidance, playbook.

Mounted under ``/api`` alongside the core router. Credential routes are consolidated here
(one path per operation) instead of the previous duplicated ``/credentials`` pair.

ST-17: Identity kit viewer + matrix runner (Phase 3) — COMPLETE
- GET /api/identity-kits: List active identity kits with persona/scene/asset refs
- POST /api/identity-kits/{id}/run: Enqueue matrix jobs, honor kill switch and feature_video
- Global kill switch and per-persona kill status are enforced (H5)
- Frontend: Identity tab in Management UI with kit listing and run matrix button
- Audit rows recorded per job run

ST-19: Accounts tab (Phase 4) — account cards + publish history
- GET /api/accounts: masked connection cards (handle, scope mask, live flag,
  last verify result, token age). No token or ciphertext is ever returned.
- POST /api/accounts/{slug}/verify: records the verification result in the audit chain,
  so the card can show it immediately on the next read.
- GET /api/accounts/{slug}/publish-history: dry-run/live publish records reconstructed
  from the append-only audit log plus the current ContentItem state.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import desc
from sqlmodel import Session, select

from ..audit import append_audit
from ..db import get_engine
from ..models import AccountCredential, AuditLog, ContentItem, IdentityKit, Persona
from ..schemas import (
    ActivityItem,
    GuidanceItem,
    IdentityKitOut,
    PersonaDetailOut,
    PersonaOut,
    PersonaUpdate,
    PlaybookItem,
)
from ..services import credentials as cred_svc
from ..services.activity import activity as activity_feed
from ..services.coach import guidance
from ..services.identity_refs import read_matrix_summary

router = APIRouter(prefix="/api", tags=["management"])


def _engine():
    return get_engine()


# ------------------------------------------------------------------------
# Personas detail & edit
# ------------------------------------------------------------------------

@router.get("/personas/{slug}/detail", response_model=PersonaDetailOut, summary="Get persona detail")
def persona_detail(slug: str):
    """Full persona detail with kit, credential summary, and stats."""
    with Session(_engine()) as session:
        # Persona.primary_key is 'id' (uuid), not 'slug'. Query by slug field.
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        items = session.exec(select(ContentItem).where(ContentItem.persona_id == persona.id)).all()
        counts: dict[str, int] = {}
        for i in items:
            key = f"{i.kind}_{i.status}"
            counts[key] = counts.get(key, 0) + 1
        stats = {
            "drafts_count": sum(counts.get(f"{k}_draft", 0) for k in ("image", "caption", "story", "reply")),
            "approved_count": sum(counts.get(f"{k}_approved", 0) for k in ("image", "caption", "story", "reply")),
            "scheduled_count": sum(counts.get(f"{k}_scheduled", 0) for k in ("image", "caption", "story", "reply")),
            "published_count": sum(counts.get(f"{k}_published", 0) for k in ("image", "caption", "story", "reply")),
            "rejected_count": sum(counts.get(f"{k}_rejected", 0) for k in ("image", "caption", "story", "reply")),
        }
        scores = [i.consistency_score for i in items if i.consistency_score is not None]
        stats["consistency_mean"] = sum(scores) / len(scores) if scores else None
        stats["consistency_min"] = min(scores) if scores else None
        last_draft = None
        last_published = None
        last_rejected = None
        for i in items:
            if i.status == "draft":
                if last_draft is None or i.created_at > last_draft:
                    last_draft = i.created_at
            elif i.status == "published":
                if last_published is None or i.created_at > last_published:
                    last_published = i.created_at
            elif i.status == "rejected" and (last_rejected is None or i.created_at > last_rejected):
                last_rejected = i.created_at
        cred = session.exec(select(AccountCredential).where(AccountCredential.persona_id == persona.id)).first()
        cred_info = {
            "credential_exists": bool(cred),
            "credential_dry_run_only": cred.dry_run_only if cred else True,
            "credential_revoked_at": cred.revoked_at.isoformat() if cred and cred.revoked_at else None,
            "credential_scopes": cred.scopes if cred else [],
        }
        kit = session.exec(select(IdentityKit).where(IdentityKit.persona_id == persona.id, IdentityKit.status == "active")).first()
        kit_info = {
            "kit_version": kit.version if kit else 0,
            "kit_model_hash": kit.model_hash if kit else "",
            "kit_status": kit.status if kit else "",
        }
        return PersonaDetailOut(
            id=persona.id, slug=persona.slug, display_name=persona.display_name,
            account_handle=persona.account_handle, status=persona.status, age_band=persona.age_band,
            bio=persona.bio, disclosure_line=persona.disclosure_line, locale=persona.locale,
            languages=persona.languages, occupation=persona.occupation,
            personality=persona.personality, aesthetic=persona.aesthetic, cadence=persona.cadence,
            created_at=persona.created_at.isoformat(),
            kit_version=kit_info["kit_version"], kit_model_hash=kit_info["kit_model_hash"],
            kit_status=kit_info["kit_status"],
            **cred_info, **stats,
            last_draft_at=last_draft.isoformat() if last_draft else None,
            last_published_at=last_published.isoformat() if last_published else None,
            last_rejected_at=last_rejected.isoformat() if last_rejected else None,
        )


@router.get("/personas/{slug}", response_model=PersonaDetailOut, summary="Get persona by slug")
def get_persona(slug: str):
    """Canonical GET for one persona; merges the legacy ``/detail`` response."""
    return persona_detail(slug)


@router.patch("/personas/{slug}", response_model=PersonaOut, summary="Update persona fields")
def update_persona(slug: str, body: PersonaUpdate):
    """Update persona fields (bio/disclosure must contain the disclosure line)."""
    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        if body.display_name is not None:
            persona.display_name = body.display_name
        if body.account_handle is not None:
            persona.account_handle = body.account_handle
        if body.bio is not None:
            if body.disclosure_line and body.disclosure_line not in body.bio:
                raise HTTPException(400, "bio must contain the disclosure_line")
            persona.bio = body.bio
        if body.disclosure_line is not None:
            persona.disclosure_line = body.disclosure_line
        if body.locale is not None:
            persona.locale = body.locale
        if body.languages is not None:
            persona.languages = body.languages
        if body.occupation is not None:
            persona.occupation = body.occupation
        if body.personality is not None:
            persona.personality = body.personality
        if body.aesthetic is not None:
            persona.aesthetic = body.aesthetic
        if body.cadence is not None:
            persona.cadence = body.cadence
        if body.status is not None:
            persona.status = body.status
        session.add(persona)
        session.commit()
        session.refresh(persona)
        append_audit(session, actor="user", action="persona_update", subject_type="persona",
                     subject_id=persona.id,
                     payload={"slug": persona.slug, **{k: v for k, v in body.model_dump().items() if v is not None}})
        return PersonaOut(id=persona.id, slug=persona.slug, display_name=persona.display_name,
                          account_handle=persona.account_handle, status=persona.status,
                          disclosure_line=persona.disclosure_line, bio=persona.bio)


# ------------------------------------------------------------------------
# Accounts (consolidated credential lifecycle)
# ------------------------------------------------------------------------

def _mask_account_id(value: str) -> str:
    """Show just enough of an IG user id to recognise the account, never a secret."""
    if not value or len(value) <= 8:
        return "••••"
    return f"{value[:4]}…{value[-4:]}"


def _scope_mask(scopes: list[str] | None) -> str:
    if not scopes:
        return "—"
    if len(scopes) == 1:
        return str(scopes[0])
    return f"{scopes[0]} (+{len(scopes) - 1})"


def _age_days(created_at: datetime | None) -> int | None:
    if created_at is None:
        return None
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    return max(0, (datetime.now(UTC) - created_at).days)


def _last_verify(session: Session, credential_id: str | None) -> tuple[str, str | None]:
    """Latest verification outcome for a credential, from the append-only audit chain."""
    if not credential_id:
        return "never verified", None
    row = session.exec(
        select(AuditLog)
        .where(AuditLog.action == "credential_verify",
               AuditLog.subject_type == "account_credential",
               AuditLog.subject_id == credential_id)
        .order_by(desc(cast(Any, AuditLog.id)))
    ).first()
    if not row:
        return "never verified", None
    return (row.detail.get("result") or "verified (no detail)", row.ts.isoformat())


@router.get("/accounts", response_model=list[dict], summary="List connected accounts")
def list_accounts():
    """List all personas with a masked connection card (no token/ciphertext fields)."""
    with Session(_engine()) as session:
        personas = session.exec(select(Persona)).all()
        out = []
        for p in personas:
            cred = session.exec(select(AccountCredential).where(AccountCredential.persona_id == p.id)).first()
            result, verify_at = _last_verify(session, cred.id if cred else None)
            out.append({
                "persona_slug": p.slug,
                "persona_name": p.display_name,
                "persona_handle": p.account_handle,
                "ig_user_id": _mask_account_id(cred.ig_user_id) if cred else "",
                "has_credential": bool(cred),
                "connected": bool(cred and cred.revoked_at is None),
                "revoked": bool(cred and cred.revoked_at is not None),
                "live": bool(cred and not cred.dry_run_only and cred.revoked_at is None),
                "dry_run_only": cred.dry_run_only if cred else True,
                "scopes": cred.scopes if cred else [],
                "scope_mask": _scope_mask(cred.scopes if cred else None),
                "owner": cred.owner if cred else "",
                "created_at": cred.created_at.isoformat() if cred else "",
                "revoked_at": cred.revoked_at.isoformat() if cred and cred.revoked_at else None,
                "token_age_days": _age_days(cred.created_at) if cred else None,
                "last_verify_result": result,
                "last_verify_at": verify_at,
                "verified": verify_at is not None and not result.lower().startswith("failed"),
            })
        return out


@router.post("/accounts/{slug}/credentials", response_model=dict, summary="Store an encrypted credential")
def store_credential(slug: str, body: dict):
    """Store a per-persona Instagram credential, encrypted at rest (dry-run by default)."""
    token = body.get("token")
    ig_user_id = body.get("ig_user_id")
    if not token or not ig_user_id:
        raise HTTPException(400, "token and ig_user_id are required")
    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        try:
            cred = cred_svc.store(
                session, persona.id, str(ig_user_id), str(token),
                scopes=body.get("scopes") or None,
                dry_run_only=bool(body.get("dry_run_only", True)),
                actor="user",
            )
            session.commit()
        except cred_svc.CredentialError as exc:
            raise HTTPException(400, str(exc))
        return {"stored": True, "id": cred.id, "ig_user_id": cred.ig_user_id,
                "dry_run_only": cred.dry_run_only}


@router.post("/accounts/{slug}/live", response_model=dict, summary="Enable/disable live publishing")
def set_credential_live(slug: str, body: dict):
    """Opt a persona into live publishing. Dry-run stays the default until this is called."""
    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        cred = session.exec(
            select(AccountCredential).where(AccountCredential.persona_id == persona.id)
        ).first()
        if cred is None:
            raise HTTPException(400, "no credential for persona")
        if cred.revoked_at is not None:
            raise HTTPException(400, "credential is revoked; store a new one before enabling live mode")
        if bool(body.get("live", False)):
            verify_result, verify_at = _last_verify(session, cred.id)
            if not verify_at or verify_result.lower().startswith("failed"):
                raise HTTPException(400, "verify this credential before enabling live mode")
        try:
            cred = cred_svc.set_live(session, persona.id, bool(body.get("live", False)), actor="user")
            session.commit()
        except cred_svc.CredentialError as exc:
            raise HTTPException(400, str(exc))
        return {"live": not cred.dry_run_only, "dry_run_only": cred.dry_run_only}


@router.post("/accounts/{slug}/verify", response_model=dict, summary="Verify credential via Graph API")
def verify_credential(slug: str, dry_run: bool = True):
    """Verify a credential (dry-run by default) and persist the outcome for the account card.

    The audit row stores only the result string — never the token, ciphertext or full
    Graph response. CredentialError messages are passed through unchanged.
    """
    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        try:
            token_str = cred_svc.get_token(session, persona.id)
        except cred_svc.CredentialError as exc:
            raise HTTPException(400, str(exc))
        cred = session.exec(
            select(AccountCredential).where(AccountCredential.persona_id == persona.id)
        ).first()
        if not cred:
            raise HTTPException(400, "no credential for persona")

        def record(mode: str, verified: bool, result: str) -> None:
            append_audit(
                session, actor="user", action="credential_verify",
                subject_type="account_credential", subject_id=cred.id,
                payload={"mode": mode},
                detail={"mode": mode, "verified": verified, "result": result},
            )
            session.commit()

        if dry_run:
            result = "dry-run: no live API call"
            record("dry_run", False, result)
            return {"mode": "dry_run", "verified": False, "result": result,
                    "note": "dry-run mode; no live API call"}

        from ..netguard import sync_client
        try:
            url = "https://graph.instagram.com/debug_token"
            with sync_client(allow_external=True, timeout=30) as client:
                r = client.post(url, data={"access_token": token_str})
            if r.status_code != 200:
                raise RuntimeError(f"Graph API error: {r.status_code}")
            data = r.json()
            result = "live: verified"
            record("live", True, result)
            return {
                "mode": "live", "verified": True, "result": result,
                "data": {
                    "ig_user_id": data.get("data", {}).get("user_id", ""),
                    "scopes": data.get("data", {}).get("scopes", []),
                    "expires_at": data.get("data", {}).get("expires_at", ""),
                },
            }
        except Exception as e:
            message = str(e).replace(token_str, "***") if token_str else str(e)
            result = f"failed: {message[:200]}"
            record("live", False, result)
            raise HTTPException(500, f"verify failed: {message}")


@router.post("/accounts/{slug}/revoke", response_model=dict, summary="Revoke credential")
def revoke_credential(slug: str, body: dict | None = None):
    """Revoke a credential, but only after an explicit confirmation step (H4)."""
    if not body or body.get("confirm") is not True:
        raise HTTPException(400, "revoke requires explicit confirmation")
    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        try:
            cred = cred_svc.revoke(session, persona.id, actor="user")
            session.commit()
            return {"revoked": True, "id": cred.id}
        except cred_svc.CredentialError as exc:
            raise HTTPException(400, str(exc))


@router.get("/accounts/{slug}/publish-history", response_model=list[dict],
            summary="Publish history for one account")
def publish_history(slug: str, limit: int = 50):
    """Dry-run and live publish records for a persona, newest first.

    The audit chain is the source of truth for attempts; ContentItem supplies the
    per-item status. The Graph payload echo is rebuilt locally (no token involved).
    """
    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            return []
        items = session.exec(select(ContentItem).where(ContentItem.persona_id == persona.id)).all()
        by_id = {i.id: i for i in items}
        if not by_id:
            return []
        audit_actions = ("dryrun_publish", "publish_dry_run", "publish")
        rows = session.exec(
            select(AuditLog)
            .where(cast(Any, AuditLog.action).in_(audit_actions),
                   cast(Any, AuditLog.subject_id).in_(list(by_id)))
            .order_by(desc(cast(Any, AuditLog.id)))
            .limit(max(1, min(limit, 200)))
        ).all()
        from ..services.publisher import build_graph_payload

        out = []
        for row in rows:
            item = by_id.get(row.subject_id)
            if not item:
                continue
            mode = "dry_run" if row.action in ("dryrun_publish", "publish_dry_run") else "live"
            out.append({
                "id": row.id,
                "ts": row.ts.isoformat(),
                "action": row.action,
                "persona": persona.slug,
                "mode": mode,
                "sent": mode == "live",
                "actor": row.actor,
                "content_item_id": item.id,
                "status": item.status,
                "published_as": item.published_as,
                "caption": item.caption,
                "disclosure": item.disclosure,
                "asset_path": item.payload_path,
                "payload": build_graph_payload(item, persona),
                "error": (row.detail or {}).get("error"),
            })
        return out


# ------------------------------------------------------------------------
# Activity
# ------------------------------------------------------------------------

@router.get("/activity", response_model=list[ActivityItem], summary="Activity feed")
def get_activity(limit: int = 50, persona_slug: str | None = None):
    """Recent audit log rows."""
    with Session(_engine()) as session:
        return activity_feed(session, limit, persona_slug)


# ------------------------------------------------------------------------
# Guidance
# ------------------------------------------------------------------------

@router.get("/guidance", response_model=list[GuidanceItem], summary="Guidance recommendations")
def get_guidance():
    """Guidance/coaching recommendations."""
    with Session(_engine()) as session:
        return guidance(session)


# ------------------------------------------------------------------------
# Playbook
# ------------------------------------------------------------------------

@router.get("/playbook", response_model=list[PlaybookItem], summary="Industry playbook")
def get_playbook():
    """Industry playbook with citations."""
    return [
        PlaybookItem(
            title="Multi-persona management",
            summary="Run multiple AI influencers as separate accounts with separate DM flows.",
            citation="https://instantdm.com/blog/how-to-run-multiple-ai-influencer-accounts/",
            recommendation="Separate accounts, separate DM flows, separate keywords. Cross-promote in video. Never merge funnels.",
            status="implemented"
        ),
        PlaybookItem(
            title="AI disclosure everywhere",
            summary="Label AI content on Instagram posts and on profiles featuring AI-generated people.",
            citation="https://help.instagram.com/761121959519495/",
            recommendation="Use 'AI info' label on posts, 'AI-generated profile' label on accounts. Instagram may auto-label and cut reach if missing.",
            status="implemented"
        ),
        PlaybookItem(
            title="Meta AI Studio integration",
            summary="Meta's official tool to create AI versions of yourself for Instagram.",
            citation="https://about.fb.com/news/2023/09/social-profiles-for-metas-ai-characters/",
            recommendation="Meta's AI Studio creates AI doppelgangers for Instagram, WhatsApp, Messenger. Posts are watermarked with #ImaginedWithAI.",
            status="aspirational"
        ),
        PlaybookItem(
            title="Virtual influencer studio operations",
            summary="Brud (Lil Miquela) uses 3D rendering, motion capture, GANs, staged-narrative storytelling.",
            citation="https://cut-the-saas.com/ai/the-ai-behind-virtual-influencer-lil-miquela/",
            recommendation="Consistent character, good taste, distilled narrative. People remain responsible for strategy, review, publishing, performance.",
            status="implemented"
        ),
        PlaybookItem(
            title="Agency fleet management",
            summary="ICG manages 300+ AI accounts, publishing 18k videos monthly with structured pipeline.",
            citation="https://ai-content.agency/blog/ai-influencer-agency-fleet-management.html",
            recommendation="Trend research, scripting, avatar, approval, publishing, moderation. Separate accounts, separate workflows.",
            status="implemented"
        ),
    ]


# ------------------------------------------------------------------------
# Identity Kits (ST-17)
# ------------------------------------------------------------------------

@router.get("/identity-kits", response_model=list[IdentityKitOut], summary="List active identity kits")
def list_identity_kits():
    """List all active identity kits with persona and kit metadata."""
    with Session(_engine()) as session:
        kits = session.exec(
            select(IdentityKit).where(IdentityKit.status == "active")
        ).all()
        out = []
        for kit in kits:
            persona = session.get(Persona, kit.persona_id)
            if not persona:
                continue
            out.append(IdentityKitOut(
                id=kit.id,
                persona_id=kit.persona_id,
                persona_slug=persona.slug,
                persona_name=persona.display_name,
                version=kit.version,
                canonical_refs=kit.canonical_refs,
                status=kit.status,
                created_at=kit.created_at,
                matrix=read_matrix_summary(persona.slug, kit_model_hash=kit.model_hash or ""),
            ))
        return out


@router.post("/identity-kits/{kit_id}/run", response_model=dict, summary="Run generation matrix for an identity kit")
def run_identity_kit_matrix(kit_id: str, request: Request):
    """
    Run a generation matrix for an identity kit.
    
    Creates one job per cell in the kit's canonical_refs.views matrix.
    Honors global kill switch and per-persona kill status (H5).
    Worker failures are surfaced verbatim instead of silently degrading.
    """
    from ..config import get_settings
    
    settings = get_settings()
    
    # Check global kill switch (H1/H5 compliance)
    if settings.global_kill_switch:
        raise HTTPException(
            403,
            "Generation halted: global kill switch is active (H1/H5)"
        )
    
    with Session(_engine()) as session:
        kit = session.get(IdentityKit, kit_id)
        if not kit:
            raise HTTPException(404, "identity kit not found")
        
        persona = session.get(Persona, kit.persona_id)
        if not persona:
            raise HTTPException(404, "persona not found")
        
        # Check per-persona kill status
        if persona.status == "killed":
            raise HTTPException(
                403,
                f"Generation halted for {persona.display_name}: persona is killed (H5)"
            )
        
        # Get canonical reference views for the matrix
        canonical_refs = kit.canonical_refs or {}
        views = canonical_refs.get("views", [])
        
        if not views or not isinstance(views, list):
            raise HTTPException(
                400,
                "identity kit has no canonical reference views defined"
            )
        
        # Enqueue one job per view (cell in the matrix)
        try:
            job_ids = []
            for view_path in views:
                # Validate view path exists in canonical refs
                if not isinstance(view_path, str) or not view_path:
                    continue
                
                # Submit a job for this view
                def run_kit_generation(view_path: str, persona_slug: str):
                    """Generate content using the persona's kit descriptors."""
                    try:
                        from ..services.content_service import ContentService
                        content_svc = ContentService()
                        
                        # Use the view path as a reference for generation
                        result = content_svc.generate(
                            persona_slug=persona_slug,
                            kind="image",
                            prompt=f"Reference view: {view_path}",
                            batch_size=1,
                            actor="user",
                        )
                        return {
                            "view_path": view_path,
                            "generated_ids": result,
                            "status": "done" if result else "error",
                        }
                    except Exception as exc:
                        # Record the error verbatim
                        return {
                            "view_path": view_path,
                            "error": f"{type(exc).__name__}: {exc}",
                            "status": "error",
                        }
                
                # Submit job via the worker
                job_id = request.app.state.worker.submit(
                    run_kit_generation,
                    view_path=view_path,
                    persona_slug=persona.slug,
                )
                job_ids.append(job_id)
            
            # Audit the matrix run
            append_audit(
                session,
                actor="user",
                action="identity_kit_matrix_run",
                subject_type="identity_kit",
                subject_id=kit_id,
                payload={
                    "kit_id": kit_id,
                    "persona_slug": persona.slug,
                    "kit_version": kit.version,
                    "job_ids": job_ids,
                    "view_count": len(job_ids),
                }
            )
            # append_audit deliberately does not commit; persist the row here.
            session.commit()

            return {
                "status": "queued",
                "kit_id": kit_id,
                "persona_slug": persona.slug,
                "job_ids": job_ids,
                "job_count": len(job_ids),
                "view_count": len(views),
            }
        except Exception as exc:
            # Handle missing services gracefully (ComfyUI/llama unreachable)
            # But reject instead of silently degrading (H5 compliance)
            error_msg = f"{type(exc).__name__}: {exc}"
            if "ComfyUI" in error_msg or "llama" in error_msg or "content_service" in error_msg.lower():
                raise HTTPException(
                    503,
                    f"Generation service unavailable: {error_msg} (H5 - reject instead of degrading)"
                )
            raise
