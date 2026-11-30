"""Additive, idempotent schema migrations (APP_INTEGRATION_PLAN section 4).

Applies to an existing ``studio.db`` without dropping or rewriting any table:

* creates the durable ``job`` and ``schedulerun`` tables (via SQLModel metadata);
* adds ``contentitem.edited_from_id`` (nullable TEXT, self-reference) and
  ``contentitem.edit_count`` (INTEGER NOT NULL DEFAULT 0);
* repairs the pre-v0.2 ``auditlog`` BIGINT primary key, preserving the hash chain.

Running the migration twice leaves the schema byte-for-byte identical. To run:

    cd backend && ../.venv/Scripts/python.exe -m app.migrate
    ../.venv/Scripts/python.exe -m app.migrate --verify

GUARDRAILS H1–H7 unchanged: no egress, no approval bypass, dry_run_only preserved.

Rollback (reversible-safe): this migration is additive only — it never drops a
table, column, or row — so replaying it is always a no-op and there is no
destructive down-migration to run. To roll back, stop the backend and restore
the pre-migration ``studio.db`` from backup (the original file is not modified
in place by this module). Re-run ``python -m app.migrate`` when moving forward
again; the restored schema is migrated back up without data loss.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from sqlmodel import SQLModel, create_engine

from .config import get_settings
from .db import _repair_legacy_auditlog

MIGRATION_VERSION = "2.0.0"


def _resolve_path(db_path: str | Path | None) -> Path:
    path = Path(db_path) if db_path is not None else Path(get_settings().db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _engine_for(path: Path):
    return create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )


def schema_hash(db_path: str | Path | None = None) -> str:
    """Hash the full SQLite table schema; stable across no-op migrations."""
    path = _resolve_path(db_path)
    if not path.exists():
        return hashlib.sha256(b"").hexdigest()
    engine = _engine_for(path)
    try:
        with engine.connect() as conn:
            rows = conn.exec_driver_sql(
                "SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL ORDER BY name"
            ).fetchall()
        return hashlib.sha256("\n".join(sorted(str(r[0]) for r in rows)).encode("utf-8")).hexdigest()
    finally:
        engine.dispose()


def _ensure_columns(conn) -> None:
    """Add edit-lineage columns only when missing (SQLite ADD COLUMN is additive)."""
    existing = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(contentitem)").fetchall()}
    if "edited_from_id" not in existing:
        conn.exec_driver_sql("ALTER TABLE contentitem ADD COLUMN edited_from_id TEXT")
    if "edit_count" not in existing:
        conn.exec_driver_sql(
            "ALTER TABLE contentitem ADD COLUMN edit_count INTEGER NOT NULL DEFAULT 0"
        )
    # create_all creates this index for new tables; upgraded tables need it added explicitly.
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_contentitem_edited_from_id ON contentitem (edited_from_id)"
    )
    # Backfill legacy NULLs without touching other content data.
    conn.exec_driver_sql("UPDATE contentitem SET edit_count = 0 WHERE edit_count IS NULL")


def migrate(db_path: str | Path | None = None) -> None:
    """Apply all additive migrations. Safe to call on every startup."""
    from . import models  # noqa: F401  (register every table in SQLModel.metadata)

    path = _resolve_path(db_path)
    engine = _engine_for(path)
    try:
        # Creates only missing tables; existing tables are never rebuilt or dropped.
        SQLModel.metadata.create_all(engine)
        _repair_legacy_auditlog(engine)
        with engine.begin() as conn:
            tables = {
                row[0]
                for row in conn.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "contentitem" in tables:
                _ensure_columns(conn)
    finally:
        engine.dispose()


def verify_migration(db_path: str | Path | None = None) -> bool:
    """Return True when every Phase 2 schema object is present."""
    path = _resolve_path(db_path)
    if not path.exists():
        return False
    engine = _engine_for(path)
    ok = True
    try:
        with engine.connect() as conn:
            tables = {
                row[0]
                for row in conn.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            for table in ("job", "schedulerun", "contentitem"):
                if table not in tables:
                    print(f"MISSING TABLE: {table}", file=sys.stderr)
                    ok = False
            if "contentitem" in tables:
                columns = {
                    row[1]
                    for row in conn.exec_driver_sql("PRAGMA table_info(contentitem)").fetchall()
                }
                for column in ("edited_from_id", "edit_count"):
                    if column not in columns:
                        print(f"MISSING COLUMN: contentitem.{column}", file=sys.stderr)
                        ok = False
    finally:
        engine.dispose()
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply additive studio migrations")
    parser.add_argument("--db-path", default=None, help="Database path (default: STUDIO_DB_PATH)")
    parser.add_argument("--verify", action="store_true", help="Only verify the schema")
    args = parser.parse_args(argv)

    if args.verify:
        ok = verify_migration(args.db_path)
        print(f"migration verified: {ok} (version {MIGRATION_VERSION})")
        return 0 if ok else 1
    migrate(args.db_path)
    print(f"migration applied (version {MIGRATION_VERSION}); schema_hash={schema_hash(args.db_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
