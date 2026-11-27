"""Phase 5 library API — audited reader/editor for voices, prompts and calendars.

The SPA never writes files or the DB directly: every read and mutation goes
through this router under the single /api origin.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from ..models import LibraryEntry
from ..services.content_service import (LIBRARY_KINDS, LibraryError, _engine,
                                         library_briefs, seed_library, update_library)

router = APIRouter(prefix="/api", tags=["library"])


class LibraryUpdate(BaseModel):
    content: str
    actor: str = "user"


def _entry_out(row: LibraryEntry, *, include_content: bool = False) -> dict:
    data = {
        "key": row.key,
        "kind": row.kind,
        "title": row.title,
        "persona_slug": row.persona_slug,
        "scene": row.scene,
        "sha256": row.sha256,
        "updated_at": row.updated_at.isoformat(),
        "updated_by": row.updated_by,
        "briefs": library_briefs(row),
    }
    if include_content:
        data["content"] = row.content
    else:
        data["preview"] = row.content[:300]
    return data


@router.get("/library")
def list_library(kind: str | None = None, persona_slug: str | None = None):
    if kind is not None and kind not in LIBRARY_KINDS:
        raise HTTPException(400, f"unknown library kind {kind!r}")
    with Session(_engine()) as session:
        seed_library(session)
        query = select(LibraryEntry)
        if kind:
            query = query.where(LibraryEntry.kind == kind)
        if persona_slug:
            query = query.where(LibraryEntry.persona_slug == persona_slug)
        rows = session.exec(query.order_by(LibraryEntry.kind, LibraryEntry.key)).all()
        return [_entry_out(row) for row in rows]


@router.get("/library/{key:path}")
def read_library(key: str):
    with Session(_engine()) as session:
        seed_library(session)
        row = session.get(LibraryEntry, key)
        if row is None:
            raise HTTPException(404, "library file not found")
        return _entry_out(row, include_content=True)


@router.put("/library/{key:path}")
def write_library(key: str, body: LibraryUpdate):
    with Session(_engine()) as session:
        try:
            row = update_library(session, key, body.content, actor=body.actor)
        except LibraryError as exc:
            raise HTTPException(400, str(exc)) from exc
        return _entry_out(row, include_content=True)
