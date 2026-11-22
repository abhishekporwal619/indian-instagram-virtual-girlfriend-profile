"""Schemas for new endpoints."""

from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional


class PersonaDetailOut(BaseModel):
    """Full persona detail with kit, credential summary, stats."""
    id: str
    slug: str
    display_name: str
    account_handle: str
    status: str
    age_band: str
    bio: str
    disclosure_line: str
    locale: str
    languages: dict
    occupation: str
    personality: dict | list
    aesthetic: str
    cadence: dict
    created_at: str
    # kit summary
    kit_version: int
    kit_model_hash: str
    kit_status: str
    # credential summary (masked)
    credential_exists: bool
    credential_dry_run_only: bool
    credential_revoked_at: Optional[str]
    credential_scopes: list
    # stats
    drafts_count: int
    approved_count: int
    scheduled_count: int
    published_count: int
    rejected_count: int
    consistency_mean: Optional[float]
    consistency_min: Optional[float]
    last_draft_at: Optional[str]
    last_published_at: Optional[str]
    last_rejected_at: Optional[str]


class PersonaUpdate(BaseModel):
    """Fields allowed to update on a persona."""
    display_name: str | None = None
    account_handle: str | None = None
    bio: str | None = None
    disclosure_line: str | None = None
    locale: str | None = None
    languages: dict | None = None
    occupation: str | None = None
    personality: dict | list | None = None
    aesthetic: str | None = None
    cadence: dict | None = None
    status: str | None = None


class ConnectionListOut(BaseModel):
    """List of connected Instagram accounts (masked)."""
    persona_slug: str
    persona_name: str
    persona_handle: str
    ig_user_id: str
    dry_run_only: bool
    scopes: list[str]
    owner: str
    created_at: str
    revoked_at: Optional[str]
    verified: bool


class ActivityItem(BaseModel):
    """Single audit row for the activity feed."""
    id: int
    ts: str
    actor: str
    action: str
    subject_type: str
    subject_id: str
    payload_hash: str
    persona: Optional[str]
    persona_name: Optional[str]
    persona_handle: Optional[str]
    detail: dict


class GuidanceItem(BaseModel):
    """A guidance recommendation."""
    level: str  # action | warn | info
    scope: str
    title: str
    detail: str
    action: dict


class PlaybookItem(BaseModel):
    """A single playbook entry with citation."""
    title: str
    summary: str
    citation: str  # URL or source reference
    recommendation: str
    status: str  # implemented | partial | aspirational
