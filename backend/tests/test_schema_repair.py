"""Schema repair: a legacy ``auditlog`` with a BIGINT primary key must be rebuilt.

SQLite only auto-assigns an ``INTEGER PRIMARY KEY``. A stale ``BIGINT PRIMARY KEY`` makes every
``append_audit`` insert fail with ``NOT NULL constraint failed: auditlog.id``, and
``create_all`` will not fix it because the table already exists. This locks in the repair.
"""

from __future__ import annotations

import sqlite3

from app.config import PROJECT_ROOT  # noqa: F401  (import check)
from app.db import get_engine, init_db
from app.models import AuditLog


def _ddl(path) -> str:
    con = sqlite3.connect(path)
    try:
        return con.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='auditlog'"
        ).fetchone()[0]
    finally:
        con.close()


def test_legacy_bigint_auditlog_pk_is_repaired(studio_env):
    db_path = studio_env / "studio.db"
    init_db()
    engine = get_engine()

    # Rewind to the broken schema, then prove init_db repairs it.
    with engine.connect() as conn:
        conn.exec_driver_sql("DROP TABLE auditlog")
        conn.commit()
    con = sqlite3.connect(db_path)
    con.execute(
        "CREATE TABLE auditlog (id BIGINT NOT NULL, ts DATETIME NOT NULL, "
        "actor VARCHAR NOT NULL, action VARCHAR NOT NULL, subject_type VARCHAR NOT NULL, "
        "subject_id VARCHAR NOT NULL, payload_hash VARCHAR NOT NULL, "
        "prev_row_hash VARCHAR NOT NULL, detail JSON, row_hash VARCHAR NOT NULL, "
        "PRIMARY KEY (id))"
    )
    con.commit()
    con.close()
    assert "BIGINT" in _ddl(db_path)

    init_db()

    ddl = _ddl(db_path)
    assert "BIGINT" not in ddl
    assert "INTEGER" in ddl
    # and inserts actually work now
    from sqlmodel import Session

    from app.audit import append_audit

    with Session(engine) as s:
        row = append_audit(s, actor="test", action="repair-check")
        s.commit()
        assert row.id is not None


def test_fresh_database_needs_no_repair(studio_env):
    init_db()
    assert "BIGINT" not in _ddl(studio_env / "studio.db")
