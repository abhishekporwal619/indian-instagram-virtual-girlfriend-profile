"""SQLite/SQLModel engine + session helpers."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlmodel import Session, SQLModel, create_engine

from .config import get_settings

_engine = None


def get_engine():
    global _engine
    if _engine is None:
        s = get_settings()
        _engine = create_engine(
            f"sqlite:///{s.db_path}",
            echo=False,
            connect_args={"check_same_thread": False},
        )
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
