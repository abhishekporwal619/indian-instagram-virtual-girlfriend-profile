"""Pydantic request/response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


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


class PersonaOut(BaseModel):
    id: str
    slug: str
    display_name: str
    account_handle: str
    status: str
    disclosure_line: str
    bio: str


class KillSwitch(BaseModel):
    global_kill: bool | None = None
    persona_slug: str | None = None
    kill: bool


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
    value: float
