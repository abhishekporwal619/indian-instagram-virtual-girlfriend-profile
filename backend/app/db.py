"""SQLite/SQLModel engine + session helpers."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from .config import get_settings

_engine = None


def _sqlite_pragmas(dbapi_conn, _record) -> None:
    """Local studio DB: WAL lets readers run while a writer is active, and a
    30s busy timeout absorbs brief contention (approval while a render runs)."""
    cur = dbapi_conn.cursor()
    try:
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
    finally:
        cur.close()


def get_engine():
    global _engine
    if _engine is None:
        s = get_settings()
        _engine = create_engine(
            f"sqlite:///{s.db_path}",
            echo=False,
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        event.listen(_engine, "connect", _sqlite_pragmas)
    return _engine


def _repair_legacy_auditlog(engine) -> bool:
    """Repair a pre-v0.2 ``auditlog`` whose primary key was declared ``BIGINT``.

    SQLite only treats an ``INTEGER PRIMARY KEY`` column as a rowid alias and assigns it
    automatically; a ``BIGINT PRIMARY KEY`` is an ordinary NOT NULL column, so every
    ``append_audit`` insert fails with ``NOT NULL constraint failed: auditlog.id``. The stale
    schema survives ``create_all`` because the table already exists, so it is rebuilt here.
    Ids are carried across so the hash chain stays intact.
    """
    with engine.connect() as conn:
        row = conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='auditlog'"
        ).first()
        if not row or "BIGINT" not in (row[0] or "").upper():
            return False
        conn.exec_driver_sql("ALTER TABLE auditlog RENAME TO _auditlog_legacy")
        conn.commit()
    SQLModel.metadata.create_all(engine)  # recreates auditlog with INTEGER PK
    cols = ("id", "ts", "actor", "action", "subject_type", "subject_id",
            "payload_hash", "prev_row_hash", "detail", "row_hash")
    with engine.connect() as conn:
        conn.exec_driver_sql(
            f"INSERT INTO auditlog ({', '.join(cols)}) "
            f"SELECT {', '.join(cols)} FROM _auditlog_legacy"
        )
        conn.exec_driver_sql("DROP TABLE _auditlog_legacy")
        conn.commit()
    return True


def init_db() -> None:
    """Create all tables and apply schema repairs. Idempotent."""
    from . import models  # noqa: F401  (register tables)

    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    _repair_legacy_auditlog(engine)


@contextmanager
def session_scope() -> Iterator[Session]:
    session = Session(get_engine())
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def persist_kill_switch(value: bool) -> None:
    """Persist the global kill switch to SQLite.

    GUARDRAILS H5: a kill must not silently clear on restart or reload_settings().
    """
    from .models import SystemState  # local import: models and db initialise together

    with Session(get_engine()) as session:
        row = session.get(SystemState, "global_kill_switch")
        if row is None:
            row = SystemState(key="global_kill_switch", value="")
        row.value = "true" if value else "false"
        session.add(row)
        session.commit()


def read_kill_switch() -> bool:
    """Read the persisted kill switch directly from SQLite, bypassing the settings cache."""
    from .models import SystemState

    with Session(get_engine()) as session:
        row = session.get(SystemState, "global_kill_switch")
        return bool(row is not None and str(row.value).lower() == "true")

