"""Data model — mirrors docs/ARCHITECTURE.md section 4.2.

Entities: Persona, IdentityKit, ContentItem, ApprovalQueue, AccountCredential, AuditLog.
No ORM relationships are used on purpose: foreign keys are plain fields and joins are
explicit queries. This keeps the state machine and the audit chain easy to reason about.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


# --- enumerations (kept as plain strings; validated in services) ---
PERSONA_STATUS = {"active", "paused", "killed"}
CONTENT_KIND = {"image", "video", "caption", "story", "reply", "comment"}
CONTENT_STATUS = {"draft", "approved", "scheduled", "published", "rejected"}
APPROVAL_STATUS = {"pending", "approved", "rejected"}
KIT_STATUS = {"active", "superseded"}


class Persona(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    slug: str = Field(unique=True, index=True)
    display_name: str
    account_handle: str
    status: str = Field(default="active")
    age_band: str = Field(default="23-30")
    bio: str = ""
    disclosure_line: str = ""
    locale: str = "en-IN"
    languages: dict = Field(default_factory=dict, sa_column=Column(JSON))
    occupation: str = ""
    personality: dict = Field(default_factory=dict, sa_column=Column(JSON))
    aesthetic: str = ""
    cadence: dict = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_now)


class IdentityKit(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    persona_id: str = Field(index=True)
    version: int = 1
    canonical_refs: dict = Field(default_factory=dict, sa_column=Column(JSON))
    locked_descriptors: dict = Field(default_factory=dict, sa_column=Column(JSON))
    wardrobe_tokens: list = Field(default_factory=list, sa_column=Column(JSON))
    palette: list = Field(default_factory=list, sa_column=Column(JSON))
    negative_prompt_list: list = Field(default_factory=list, sa_column=Column(JSON))
    seed_policy: dict = Field(default_factory=dict, sa_column=Column(JSON))
    camera_defaults: dict = Field(default_factory=dict, sa_column=Column(JSON))
    face_embedding_ref: str = ""
    model_hash: str = ""
    status: str = Field(default="active")
    created_at: datetime = Field(default_factory=_now)


class ContentItem(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    persona_id: str = Field(index=True)
    kind: str
    status: str = Field(default="draft", index=True)
    payload_path: str = ""
    caption: str = ""
    disclosure: bool = False
    disclosure_label_path: str = ""
    seed: int | None = None
    full_prompt: str = ""
    model_hash: str = ""
    consistency_score: float | None = None
    dedupe_phash: str = ""
    c2pa_path: str = ""
    published_as: str | None = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    status_changed_at: datetime = Field(default_factory=_now)
    detail: dict = Field(default_factory=dict, sa_column=Column(JSON))
    edited_from_id: str | None = Field(default=None, foreign_key="contentitem.id", nullable=True, index=True)
    edit_count: int = Field(default=0, nullable=False)


class ApprovalQueue(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    content_item_id: str = Field(index=True)
    batch_id: str | None = None
    status: str = Field(default="pending", index=True)
    requested_at: datetime = Field(default_factory=_now)
    expires_at: datetime | None = None
    decided_by: str | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None


class AccountCredential(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    persona_id: str = Field(unique=True, index=True)
    ig_user_id: str
    token_ciphertext: bytes = Field(default=b"")
    scopes: list = Field(default_factory=list, sa_column=Column(JSON))
    owner: str = Field(default="user")
    dry_run_only: bool = True
    created_at: datetime = Field(default_factory=_now)
    revoked_at: datetime | None = None


class AuditLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ts: datetime = Field(default_factory=_now)
    actor: str
    action: str
    subject_type: str = ""
    subject_id: str = ""
    payload_hash: str = ""
    prev_row_hash: str = ""
    detail: dict = Field(default_factory=dict, sa_column=Column(JSON))
    row_hash: str = ""


class SystemState(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str = Field(default="")


class LibraryEntry(SQLModel, table=True):
    """Phase 5 library: DB-backed mirror of content/voices, prompts and calendars.

    Files remain the on-disk source for the renderer; this table is the API-facing
    source of truth for the Library UI and Studio prefill. Every mutation is audited.
    """

    key: str = Field(primary_key=True)  # e.g. "voices/ananya-iyer.md"
    kind: str = Field(index=True)  # voices | prompts | calendars
    title: str
    persona_slug: str = Field(default="", index=True)
    scene: str = Field(default="")
    content: str
    sha256: str
    updated_at: datetime = Field(default_factory=_now)
    updated_by: str = "user"


# --- Phase 2: Durable job system tables (additive migration) ---


class Job(SQLModel, table=True):
    """Durable job record (Phase 2 of APP_INTEGRATION_PLAN.md).

    Survives restarts, feeds Schedule → RunLog and Studio → job monitor.
    """

    id: str = Field(default_factory=_uuid, primary_key=True)
    kind: str  # e.g., "generate", "caption", "image", "matrix", "cleanup"
    actor: str  # e.g., "system:scheduler", "user", "api:studio/generate"
    payload: dict = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = Field(default="queued", index=True)  # queued | running | done | error | cancelled
    progress: float | None = None  # 0.0-1.0 progress for long-running jobs
    error: str | None = None
    result: dict | None = Field(default=None, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_now)
    finished_at: datetime | None = None


class ScheduleRun(SQLModel, table=True):
    """Schedule run record (Phase 2 of APP_INTEGRATION_PLAN.md).

    Tracks scheduler executions: cron/manual trigger, success/failure, items created.
    """

    id: str = Field(default_factory=_uuid, primary_key=True)
    persona_id: str = Field(index=True)
    job_id: str = Field(index=True)  # FK to Job table (nullable for manual runs)
    trigger: str = Field(index=True)  # cron | manual
    started_at: datetime = Field(default_factory=_now)
    finished_at: datetime | None = None
    items_created: int = 0  # number of ContentItem rows created
    ok: bool = False  # True if all items created successfully
    error: str | None = None


class PostFeedback(SQLModel, table=True):
    """One performance reading for one already-published post (C1 feedback loop).

    Feedback is *read by a human* off the live post — the studio never scrapes the page
    and never infers a number. A later reading for the same item supersedes an earlier
    one; the summary always uses the newest per item.
    """

    id: str = Field(default_factory=_uuid, primary_key=True)
    content_item_id: str = Field(index=True)
    persona_id: str = Field(index=True)
    permalink: str = ""
    likes: int = 0
    saves: int = 0
    comments: int = 0
    reach: int = 0  # 0 means "operator did not read insights"
    note: str = ""  # the operator's qualitative read, in their own words
    source: str = "operator"
    captured_at: datetime = Field(default_factory=_now, index=True)
    recorded_by: str = "user"
