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
    30s busy timeout absorbs brief contention (approval while a render runs).

    ``foreign_keys`` is deliberately NOT enabled here. The schema declares no FK
    constraints at all (models.py: "foreign keys are plain fields and joins are
    explicit queries"), so switching the pragma on would enforce nothing while looking
    like a control. Referential integrity is verified by the orphan scan in
    ``scripts/verify_all.sh`` instead. Do not add the pragma without also declaring the
    constraints, and do not declare them without a table rebuild on every live DB.
    """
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
            # BEGIN IMMEDIATE: SQLite allows one writer, and in WAL a reader that later
            # writes can be refused with SQLITE_BUSY_SNAPSHOT — which busy_timeout does
            # NOT retry. Observed live: four persona schedules all fire at 09:00, and one
            # job died with "database is locked" inside its audit insert. Taking the write
            # lock when a write transaction starts makes concurrent writers queue on
            # busy_timeout instead of deadlocking. Reads stay deferred (pysqlite only
            # begins a transaction before DML), so read concurrency is unaffected.
            connect_args={"check_same_thread": False, "timeout": 30,
                          "isolation_level": "IMMEDIATE"},
        )
        event.listen(_engine, "connect", _sqlite_pragmas)
    return _engine


def _repair_legacy_auditlog(engine) -> bool:
    """Repair a pre-v0.2 ``auditlog`` whose primary key was declared ``BIGINT``."""
    with engine.connect() as conn:
        row = conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='auditlog'"
        ).first()
        if not row or "BIGINT" not in (row[0] or "").upper():
            return False
        conn.exec_driver_sql("ALTER TABLE auditlog RENAME TO _auditlog_legacy")
        conn.commit()
    SQLModel.metadata.create_all(engine)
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
    """Persist the global kill switch to SQLite (GUARDRAILS H5)."""
    from .models import SystemState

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


GUARDRAILS_KEY = "guardrails_enabled"


def persist_guardrails(value: bool) -> None:
    """Persist the owner-authorized internal guardrail override (docs/GUARDRAILS.md section 4a)."""
    from .models import SystemState

    with Session(get_engine()) as session:
        row = session.get(SystemState, GUARDRAILS_KEY)
        if row is None:
            row = SystemState(key=GUARDRAILS_KEY, value="")
        row.value = "true" if value else "false"
        session.add(row)
        session.commit()


def read_guardrails() -> bool:
    """Read the override directly from SQLite. Default ON (guardrails active)."""
    from .models import SystemState

    with Session(get_engine()) as session:
        row = session.get(SystemState, GUARDRAILS_KEY)
        return True if row is None else str(row.value).lower() == "true"


SCHEDULER_ARMED_KEY = "scheduler_armed"


def persist_scheduler_armed(value: bool) -> bool:
    """Persist the operator's draft-scheduler arming choice (decision C7).

    Arming is an *operator action*, not a config file edit: it is recorded in SQLite so
    the Schedule tab can arm/disarm it without restarting the backend, and so every
    change is auditable. It is deliberately NOT part of the settings cache.
    """
    from .models import SystemState

    with Session(get_engine()) as session:
        row = session.get(SystemState, SCHEDULER_ARMED_KEY)
        if row is None:
            row = SystemState(key=SCHEDULER_ARMED_KEY, value="")
        row.value = "true" if value else "false"
        session.add(row)
        session.commit()
    return bool(value)


def read_scheduler_armed(default: bool = False) -> bool:
    """Effective arming switch: the persisted operator choice, else the env default.

    ``STUDIO_ARM_SCHEDULER`` remains the shipped default (off). Once the operator has
    pressed Arm or Disarm in the Schedule tab, the persisted value wins — otherwise
    the UI button would appear to work and have no effect after a restart.
    """
    from .models import SystemState

    with Session(get_engine()) as session:
        row = session.get(SystemState, SCHEDULER_ARMED_KEY)
        value = str(row.value).strip().lower() if row is not None else ""
    if value in {"true", "false"}:
        return value == "true"
    return bool(default)


AUTOMATION_MODE_KEY = "automation_mode"
VALID_AUTOMATION_MODES = ("manual", "assisted")


def persist_automation_mode(value: str) -> str:
    """Persist the operator-selected operating mode.

    ``manual``  — no scheduled draft jobs; the operator triggers every generation.
    ``assisted`` — scheduled draft jobs run on each persona's cadence.

    Both modes still require explicit human approval before anything is published.
    There is no unattended-publish mode (GUARDRAILS H4).
    """
    if value not in VALID_AUTOMATION_MODES:
        raise ValueError(f"invalid automation mode: {value!r}")
    from .models import SystemState

    with Session(get_engine()) as session:
        row = session.get(SystemState, AUTOMATION_MODE_KEY)
        if row is None:
            row = SystemState(key=AUTOMATION_MODE_KEY, value="")
        row.value = value
        session.add(row)
        session.commit()
    return value


def read_automation_mode() -> str:
    """Read the persisted operating mode. Default: assisted (matches the shipped cadence)."""
    from .models import SystemState

    with Session(get_engine()) as session:
        row = session.get(SystemState, AUTOMATION_MODE_KEY)
        value = str(row.value).lower() if row is not None else ""
    return value if value in VALID_AUTOMATION_MODES else "assisted"
