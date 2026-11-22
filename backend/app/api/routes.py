"""New endpoints for the studio dashboard (accounts, personas detail, activity, coach, playbook)."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException
from sqlmodel import Session, select
from ..models import Persona, AccountCredential, ContentItem, ApprovalQueue, IdentityKit
from ..services.activity import activity as activity_feed
from ..services.coach import guidance
from ..services import credentials as cred_svc
from ..services import publisher as publisher_svc
from ..schemas_new import PersonaDetailOut, PersonaUpdate, ConnectionListOut, ActivityItem, GuidanceItem, PlaybookItem
from ..schemas import PersonaOut
from ..config import get_settings
from ..db import get_engine
from datetime import datetime, timezone


router = APIRouter(prefix="/api", tags=["new"])


def _engine():
    return get_engine()


# ------------------------------------------------------------------------
# Personas detail & edit
# ------------------------------------------------------------------------

@router.get("/personas/{slug}/detail", response_model=PersonaDetailOut, summary="Get persona detail")
def persona_detail(slug: str):
    """Full persona detail with kit, credential summary, and stats."""
    with Session(_engine()) as session:
        # Fix: Persona.primary_key is 'id' (uuid), not 'slug'. Query by slug field.
        persona = session.get(Persona, slug)  # This still uses slug as the key, which is wrong!
        # Actually, get() uses the primary key. We need to query by slug field.
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        # stats
        items = session.exec(select(ContentItem).where(ContentItem.persona_id == persona.id)).all()
        counts = {}
        for i in items:
            k = i.kind
            s = i.status
            key = f"{k}_{s}"
            counts[key] = counts.get(key, 0) + 1
        stats = {
            "drafts_count": counts.get("image_draft", 0) + counts.get("caption_draft", 0) + counts.get("story_draft", 0) + counts.get("reply_draft", 0),
            "approved_count": counts.get("image_approved", 0) + counts.get("caption_approved", 0) + counts.get("story_approved", 0) + counts.get("reply_approved", 0),
            "scheduled_count": counts.get("image_scheduled", 0) + counts.get("caption_scheduled", 0) + counts.get("story_scheduled", 0) + counts.get("reply_scheduled", 0),
            "published_count": counts.get("image_published", 0) + counts.get("caption_published", 0) + counts.get("story_published", 0) + counts.get("reply_published", 0),
            "rejected_count": counts.get("image_rejected", 0) + counts.get("caption_rejected", 0) + counts.get("story_rejected", 0) + counts.get("reply_rejected", 0),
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
            elif i.status == "rejected":
                if last_rejected is None or i.created_at > last_rejected:
                    last_rejected = i.created_at
        # credential summary
        cred = session.exec(select(AccountCredential).where(AccountCredential.persona_id == persona.id)).first()
        cred_info = {
            "credential_exists": bool(cred),
            "credential_dry_run_only": cred.dry_run_only if cred else True,
            "credential_revoked_at": cred.revoked_at.isoformat() if cred and cred.revoked_at else None,
            "credential_scopes": cred.scopes if cred else [],
        }
        # kit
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
            kit_version=kit_info["kit_version"], kit_model_hash=kit_info["kit_model_hash"], kit_status=kit_info["kit_status"],
            **cred_info, **stats,
            last_draft_at=last_draft.isoformat() if last_draft else None,
            last_published_at=last_published.isoformat() if last_published else None,
            last_rejected_at=last_rejected.isoformat() if last_rejected else None,
        )


@router.patch("/personas/{slug}", response_model=PersonaOut, summary="Update persona fields")
def update_persona(slug: str, body: PersonaUpdate):
    """Update persona fields (bio/disclosure must contain the disclosure line)."""
    from ..schemas import PersonaOut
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
        from ..audit import append_audit
        append_audit(session, actor="user", action="persona_update", subject_type="persona",
                     subject_id=persona.id, payload={"slug": persona.slug, **{k: v for k, v in body.model_dump().items() if v is not None}})
        return PersonaOut(id=persona.id, slug=persona.slug, display_name=persona.display_name,
                         account_handle=persona.account_handle, status=persona.status,
                         disclosure_line=persona.disclosure_line, bio=persona.bio)


# ------------------------------------------------------------------------
# Accounts
# ------------------------------------------------------------------------

@router.get("/accounts", response_model=list[ConnectionListOut], summary="List connected accounts")
def list_accounts():
    """List all connected Instagram accounts (masked)."""
    with Session(_engine()) as session:
        personas = session.exec(select(Persona)).all()
        out = []
        for p in personas:
            cred = session.exec(select(AccountCredential).where(AccountCredential.persona_id == p.id)).first()
            out.append(ConnectionListOut(
                persona_slug=p.slug, persona_name=p.display_name, persona_handle=p.account_handle,
                ig_user_id=cred.ig_user_id if cred else "", dry_run_only=cred.dry_run_only if cred else True,
                scopes=cred.scopes if cred else [], owner=cred.owner if cred else "",
                created_at=cred.created_at.isoformat() if cred else "",
                revoked_at=cred.revoked_at.isoformat() if cred and cred.revoked_at else None,
                verified=False,
            ))
        return out


@router.post("/credentials", response_model=dict, summary="Store an encrypted credential")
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


@router.post("/credentials/{slug}/live", response_model=dict, summary="Enable/disable live publishing for a persona")
def set_credential_live(slug: str, body: dict):
    """Opt a persona into live publishing. Dry-run stays the default until this is called."""
    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        try:
            cred = cred_svc.set_live(session, persona.id, bool(body.get("live", False)), actor="user")
            session.commit()
        except cred_svc.CredentialError as exc:
            raise HTTPException(400, str(exc))
        return {"live": not cred.dry_run_only, "dry_run_only": cred.dry_run_only}


@router.post("/credentials/{slug}/verify", response_model=dict, summary="Verify credential via Graph API")
def verify_credential(slug: str, dry_run: bool = True):
    """Verify a credential via Graph API debug_token (opt-in, audited)."""
    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        try:
            token_str = cred_svc.get_token(session, persona.id)
        except cred_svc.CredentialError as exc:
            raise HTTPException(400, str(exc))
        if dry_run:
            return {"mode": "dry_run", "verified": False, "note": "dry-run mode; no live API call"}
        # Live verify
        from ..netguard import sync_client
        try:
            url = f"https://graph.instagram.com/debug_token"
            with sync_client(allow_external=True, timeout=30) as client:
                r = client.post(url, data={"access_token": token_str})
            if r.status_code != 200:
                raise HTTPException(400, f"Graph API error: {r.status_code}")
            data = r.json()
            return {
                "mode": "live", "verified": True,
                "data": {
                    "ig_user_id": data.get("data", {}).get("user_id", ""),
                    "scopes": data.get("data", {}).get("scopes", []),
                    "expires_at": data.get("data", {}).get("expires_at", ""),
                },
            }
        except Exception as e:
            from ..audit import append_audit
            from datetime import datetime, timezone
            append_audit(session, actor="user", action="credential_verify", subject_type="account_credential",
                         subject_id=persona.id, payload={"error": str(e)})
            raise HTTPException(500, f"verify failed: {e}")


@router.post("/credentials/{slug}/revoke", response_model=dict, summary="Revoke credential")
def revoke_credential(slug: str):
    """Revoke a credential."""
    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        if not persona:
            raise HTTPException(404, "persona not found")
        try:
            cred = cred_svc.revoke(session, persona.id, actor="user")
            from ..audit import append_audit
            append_audit(session, actor="user", action="credential_revoke", subject_type="account_credential",
                         subject_id=cred.id, payload={})
            return {"revoked": True, "id": cred.id}
        except cred_svc.CredentialError as exc:
            raise HTTPException(400, str(exc))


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
