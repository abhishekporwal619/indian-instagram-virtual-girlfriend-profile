"""Pydantic request/response schemas — single source for every API surface."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

# ---------------------------------------------------------------------------
# Personas
# ---------------------------------------------------------------------------


class PersonaCreate(BaseModel):
    slug: str
    display_name: str
    account_handle: str
    bio: str = ""
    disclosure_line: str = ""
    locale: str = "en-IN"
    languages: dict = {}
    occupation: str = ""
    personality: dict = {}
    aesthetic: str = ""
    cadence: dict = {}
    age_band: str = "23-30"

    @field_validator("slug")
    @classmethod
    def valid_slug(cls, value: str) -> str:
        import re

        slug = value.strip()
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            raise ValueError("slug must be lowercase letters, digits and hyphens only")
        return slug

    @field_validator("display_name", "account_handle")
    @classmethod
    def non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("this field is required")
        return value

    @model_validator(mode="after")
    def disclosure_and_age(self):
        """H3: a persona may only be created with a visible disclosure in its bio."""
        if self.disclosure_line.strip() and self.disclosure_line not in self.bio:
            raise ValueError("bio must contain the disclosure_line")
        if not self.disclosure_line.strip():
            raise ValueError("disclosure_line is required (H3)")
        if self.age_band != "23-30":
            raise ValueError("personas must be adults (age band 23-30)")
        return self


class PersonaOut(BaseModel):
    id: str
    slug: str
    display_name: str
    account_handle: str
    status: str
    disclosure_line: str
    bio: str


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
    credential_revoked_at: str | None
    credential_scopes: list
    # stats
    drafts_count: int
    approved_count: int
    scheduled_count: int
    published_count: int
    rejected_count: int
    consistency_mean: float | None
    consistency_min: float | None
    last_draft_at: str | None
    last_published_at: str | None
    last_rejected_at: str | None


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


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------


class KillSwitch(BaseModel):
    global_kill: bool | None = None
    persona_slug: str | None = None
    kill: bool


class AutomationModeRequest(BaseModel):
    mode: str


class GuardrailsRequest(BaseModel):
    enabled: bool


class SchedulerArmRequest(BaseModel):
    """Arm/disarm the draft scheduler (decision C7).

    ``confirm`` must be True: arming makes the app generate drafts on a timer, which
    is an owner decision. Drafts still need human approval; nothing publishes.
    """

    armed: bool
    confirm: bool = False


class VoicePreviewRequest(BaseModel):
    """Render a voiceover locally (Piper or expressive Chatterbox). No upload/publish."""

    text: str
    persona_slug: str | None = None
    voice: str | None = None
    engine: str | None = None  # auto | kokoro | chatterbox | piper
    language: str | None = None  # en | hi | hinglish
    mood: str | None = None  # neutral | warm | playful | excited | calm | serious


class VoiceMuxRequest(BaseModel):
    """Locally mux a rendered voiceover WAV onto an existing video draft."""

    video: str = Field(..., min_length=1, max_length=1000)
    audio: str = Field(..., min_length=1, max_length=1000)


class GenerateRequest(BaseModel):
    persona_slug: str
    kind: str = "image"  # image | caption | story | reply | video
    prompt: str | None = None
    batch_size: int = Field(default=1, ge=1, le=4)


class ApprovalDecision(BaseModel):
    content_item_id: str
    decision: str  # approve | reject
    note: str = ""
    batch_id: str | None = None


class ExportBundleRequest(BaseModel):
    """Ids of already-approved content items to include in a manual export bundle."""

    ids: list[str]


class PairingRequest(BaseModel):
    """Which approved caption drafts to attach to renders. Omit to pair everything."""

    caption_ids: list[str] | None = None


class ManualPublishRequest(BaseModel):
    """The permalink of a post the operator made by hand, recorded back into the studio."""

    content_item_id: str
    url: str
    note: str = ""


class EditCaptionRequest(BaseModel):
    caption: str


class BatchApproval(BaseModel):
    content_item_ids: list[str]
    decision: str
    note: str = ""
    batch_id: str | None = None


class BatchApprovalConfirmation(BaseModel):
    content_item_ids: list[str]
    decision: str  # approve | reject
    note: str = ""
    batch_id: str | None = None


class BatchWarning(BaseModel):
    content_item_ids: list[str]
    decision: str
    note: str = ""
    batch_id: str | None = None


class ContentOut(BaseModel):
    id: str
    persona_id: str
    kind: str
    status: str
    caption: str = ""
    consistency_score: float | None = None
    disclosure: bool = False
    payload_path: str = ""
    seed: int | None = None
    created_at: datetime


class AuditOut(BaseModel):
    id: int
    ts: datetime
    actor: str
    action: str
    subject_type: str
    subject_id: str
    payload_hash: str
    row_hash: str
    detail: dict = {}


class MetricRow(BaseModel):
    metric: str
    value: float | None  # None = not measurable yet (never a fake 0.0)
    note: str | None = None  # human-readable context (an ISO timestamp, a category name)


# ---------------------------------------------------------------------------
# Accounts / activity / guidance / playbook
# ---------------------------------------------------------------------------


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
    revoked_at: str | None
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
    persona: str | None
    persona_name: str | None
    persona_handle: str | None
    detail: dict


class GuidanceItem(BaseModel):
    """A guidance recommendation."""

    level: str  # action | warn | info
    scope: str
    title: str
    detail: str
    action: dict
    count: int | None = None


class PlaybookItem(BaseModel):
    """A single playbook entry with citation."""

    title: str
    summary: str
    citation: str  # URL or source reference
    recommendation: str
    status: str  # implemented | partial | aspirational


# ---------------------------------------------------------------------------
# Identity Kits
# ---------------------------------------------------------------------------


class IdentityKitOut(BaseModel):
    """Detailed identity kit for the viewer."""

    id: str
    persona_id: str
    persona_slug: str
    persona_name: str
    version: int
    canonical_refs: dict
    status: str
    created_at: datetime
    # Matrix results are read from disk and re-verified; a stale JSON claim
    # with missing shots or a hash-fallback embedder is reported as uncertified.
    matrix: dict | None = None


# ---------------------------------------------------------------------------
# Post feedback (C1 loop)
# ---------------------------------------------------------------------------


class FeedbackCapture(BaseModel):
    """One performance reading, typed in by the operator from the live post."""

    content_item_id: str
    likes: int = Field(default=0, ge=0)
    saves: int = Field(default=0, ge=0)
    comments: int = Field(default=0, ge=0)
    reach: int = Field(default=0, ge=0)
    note: str = Field(default="", max_length=2000)
