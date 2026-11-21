"""Per-persona Graph API credential storage (strict 1:1, encrypted at rest)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlmodel import Session, select

from ..audit import append_audit
from ..models import AccountCredential
from .crypto import decrypt, encrypt


class CredentialError(RuntimeError):
    pass


def store(session: Session, persona_id: str, ig_user_id: str, token: str, *,
          scopes: list[str] | None = None, dry_run_only: bool = True,
          actor: str = "user") -> AccountCredential:
    existing = session.exec(
        select(AccountCredential).where(AccountCredential.persona_id == persona_id)
    ).first()
    if existing:
        raise CredentialError("persona already has a credential; revoke it first (strict 1:1)")
    cred = AccountCredential(
        persona_id=persona_id,
        ig_user_id=ig_user_id,
        token_ciphertext=encrypt(token),
        scopes=scopes or ["instagram_basic", "instagram_content_publish"],
        owner=actor,
        dry_run_only=dry_run_only,
    )
    session.add(cred)
    session.flush()
    append_audit(session, actor=actor, action="credential_store", subject_type="account_credential",
                 subject_id=cred.id, payload={"ig_user_id": ig_user_id, "dry_run_only": dry_run_only})
    return cred


def get_token(session: Session, persona_id: str) -> str:
    cred = session.exec(
        select(AccountCredential).where(AccountCredential.persona_id == persona_id)
    ).first()
    if not cred or not cred.token_ciphertext:
        raise CredentialError("no credential for persona")
    if cred.revoked_at is not None:
        raise CredentialError("credential revoked")
    return decrypt(cred.token_ciphertext)


def set_live(session: Session, persona_id: str, live: bool, *, actor: str = "user") -> AccountCredential:
    cred = session.exec(
        select(AccountCredential).where(AccountCredential.persona_id == persona_id)
    ).first()
    if not cred:
        raise CredentialError("no credential for persona")
    cred.dry_run_only = not live
    session.add(cred)
    append_audit(session, actor=actor, action="credential_live_toggle",
                 subject_type="account_credential", subject_id=cred.id,
                 payload={"dry_run_only": cred.dry_run_only})
    return cred


def revoke(session: Session, persona_id: str, *, actor: str = "user") -> AccountCredential:
    cred = session.exec(
        select(AccountCredential).where(AccountCredential.persona_id == persona_id)
    ).first()
    if not cred:
        raise CredentialError("no credential for persona")
    cred.revoked_at = datetime.now(timezone.utc)
    session.add(cred)
    append_audit(session, actor=actor, action="credential_revoke",
                 subject_type="account_credential", subject_id=cred.id, payload={})
    return cred
