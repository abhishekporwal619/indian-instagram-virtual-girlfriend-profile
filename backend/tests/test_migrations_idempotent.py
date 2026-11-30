"""Phase 2 migration tests (APP_INTEGRATION_PLAN section 4).

Verifies the additive migration is idempotent, preserves existing rows, and
that jobs/schedule runs are durable across component instances (process restart
equivalent at the unit level).
"""

from __future__ import annotations

import hashlib
import sqlite3

import pytest
from app.db import get_engine
from app.migrate import migrate, schema_hash, verify_migration
from app.models import Job, ScheduleRun
from sqlmodel import Session, select

# A representative pre-Phase-2 schema: only the original tables, with no
# edit-lineage columns and no Job/ScheduleRun tables.
LEGACY_DDL = [
    "CREATE TABLE persona (id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT 'active')",
    "CREATE TABLE identitykit (id TEXT PRIMARY KEY, persona_id TEXT NOT NULL, payload TEXT)",
    "CREATE TABLE contentitem (id TEXT PRIMARY KEY, persona_id TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL, caption TEXT, created_at TEXT)",
    "CREATE TABLE approvalqueue (id TEXT PRIMARY KEY, item_id TEXT NOT NULL, status TEXT NOT NULL)",
    "CREATE TABLE accountcredential (id TEXT PRIMARY KEY, platform TEXT NOT NULL, username TEXT)",
    "CREATE TABLE auditlog (id INTEGER PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL, ts TEXT NOT NULL, prev_hash TEXT, hash TEXT)",
    "CREATE TABLE systemstate (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
]

LEGACY_ROWS = {
    "persona": ("p1", "legacy-persona", "active"),
    "identitykit": ("i1", "p1", '{"voice": "calm"}'),
    "contentitem": ("c1", "p1", "caption", "approved", "hello world", "2026-01-01T00:00:00"),
    "approvalqueue": ("a1", "c1", "approved"),
}


def _write_legacy(path) -> None:
    conn = sqlite3.connect(path)
    try:
        for ddl in LEGACY_DDL:
            conn.execute(ddl)
        for table, values in LEGACY_ROWS.items():
            placeholders = ", ".join("?" for _ in values)
            conn.execute(f"INSERT INTO {table} VALUES ({placeholders})", values)
        conn.commit()
    finally:
        conn.close()


def _schema_snapshot(path):
    conn = sqlite3.connect(path)
    try:
        ddl = "\n".join(
            str(row[0])
            for row in conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL ORDER BY name"
            )
        )
        rows = {
            table: [
                tuple(row[: len(LEGACY_ROWS[table])])
                for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")
            ]
            for table in LEGACY_ROWS
        }
        columns = {
            row[1]: (row[2], row[3], row[4])
            for row in conn.execute("PRAGMA table_info(contentitem)")
        }
        return ddl, rows, columns
    finally:
        conn.close()


@pytest.fixture
def legacy_db(tmp_path):
    path = tmp_path / "legacy.db"
    _write_legacy(path)
    return path


def test_migrations_idempotent(legacy_db):
    migrate(str(legacy_db))
    ddl_before, rows_before, columns_before = _schema_snapshot(legacy_db)
    hash_before = schema_hash(str(legacy_db))

    assert columns_before["edited_from_id"][0].upper() == "TEXT"
    assert columns_before["edit_count"][0].upper() == "INTEGER"
    assert int(columns_before["edit_count"][1]) == 1  # NOT NULL
    assert str(columns_before["edit_count"][2]) == "0"  # DEFAULT 0

    migrate(str(legacy_db))
    ddl_after, rows_after, columns_after = _schema_snapshot(legacy_db)

    assert ddl_before == ddl_after, "second migration changed the schema"
    assert columns_before == columns_after
    assert hash_before == schema_hash(str(legacy_db))
    assert hash_before == hashlib.sha256(ddl_before.encode("utf-8")).hexdigest()
    assert verify_migration(str(legacy_db)) is True


def test_migration_preserves_data(legacy_db):
    _, before, _ = _schema_snapshot(legacy_db)
    migrate(str(legacy_db))
    migrate(str(legacy_db))
    _, after, _ = _schema_snapshot(legacy_db)
    assert after == before, "migration modified existing rows"

    from sqlmodel import create_engine
    engine = create_engine(f"sqlite:///{legacy_db}", connect_args={"check_same_thread": False})
    try:
        with Session(engine) as session:
            assert session.exec(select(Job)).all() == []
            assert session.exec(select(ScheduleRun)).all() == []
    finally:
        engine.dispose()


def test_migration_creates_tables_and_columns(legacy_db):
    migrate(str(legacy_db))
    conn = sqlite3.connect(legacy_db)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"job", "schedulerun", "contentitem"} <= tables
        columns = {r[1] for r in conn.execute("PRAGMA table_info(contentitem)")}
        assert {"edited_from_id", "edit_count"} <= columns
        indexes = {r[1] for r in conn.execute("PRAGMA index_list(contentitem)")}
        assert "ix_contentitem_edited_from_id" in indexes
    finally:
        conn.close()


def test_jobs_survive_worker_restart(db_init):
    """A new Worker instance (process-restart equivalent) sees persisted jobs."""
    from app.worker import Worker

    worker = Worker()
    job_id = worker.submit(
        lambda: {"ok": True},
        persona_slug="durable-persona",
        kind="caption",
        actor="user",
    )
    assert job_id

    with Session(get_engine()) as session:
        row = session.get(Job, job_id)
        assert row is not None
        assert row.kind == "caption"
        assert row.actor == "user"
        assert row.payload["persona_slug"] == "durable-persona"

    restarted = Worker()
    snapshot = restarted.get(job_id)
    assert snapshot is not None
    assert snapshot["id"] == job_id
    assert snapshot["status"] in {"queued", "running", "done", "error"}
    assert any(j["id"] == job_id for j in restarted.list_jobs(limit=50))


def test_scheduler_run_records_durable_job(db_init):
    from app.models import Persona
    from app.services.scheduler import SchedulerService

    with Session(get_engine()) as session:
        session.add(Persona(
            slug="sched",
            display_name="Sched",
            account_handle="@sched",
            status="active",
        ))
        session.commit()

    calls: list[tuple[str, str]] = []

    def fake_generate(slug, kind, actor=None):
        calls.append((slug, kind))

    service = SchedulerService.__new__(SchedulerService)
    service.content = type("FakeContent", (), {"generate": staticmethod(fake_generate)})()
    service._run_job("sched")

    assert calls == [("sched", "caption"), ("sched", "image")]
    with Session(get_engine()) as session:
        runs = session.exec(select(ScheduleRun)).all()
        assert len(runs) == 1
        run = runs[0]
        assert run.ok is True
        assert run.items_created == 2
        job = session.get(Job, run.job_id)
        assert job is not None
        assert job.kind == "schedule"
        assert job.actor == "system:scheduler"
        assert job.status == "done"
