"""S8 / ARCHITECTURE §4.3 invariant 4: append-only hash chain, tamper-evident."""

from __future__ import annotations

from sqlmodel import Session, select

from app.audit import append_audit, payload_hash, verify_chain
from app.db import get_engine


def test_chain_is_valid(db_init):
    with Session(get_engine()) as s:
        append_audit(s, actor="user", action="test", payload={"a": 1})
        append_audit(s, actor="system:x", action="test2", payload={"b": 2})
        s.commit()
        ok, n, bad = verify_chain(s)
        assert ok and n == 2 and bad is None


def test_tampering_breaks_chain(db_init):
    with Session(get_engine()) as s:
        row = append_audit(s, actor="user", action="approve", payload={"x": 1})
        s.commit()
        row_id = row.id
    with Session(get_engine()) as s:
        from app.models import AuditLog

        victim = s.get(AuditLog, row_id)
        victim.detail = {"x": 999}  # simulate an in-place edit
        s.add(victim)
        s.commit()
    with Session(get_engine()) as s:
        ok, n, bad = verify_chain(s)
        assert not ok
        assert bad == row_id


def test_payload_hash_is_stable():
    assert payload_hash({"a": 1, "b": 2}) == payload_hash({"b": 2, "a": 1})
    assert payload_hash("hello") == payload_hash("hello")
    assert payload_hash({"a": 1}) != payload_hash({"a": 2})


def test_concurrent_appends_keep_chain_valid(db_init):
    """Two writer threads must not produce two rows sharing a prev_row_hash.

    Regression test for docs/AUDIT_CHAIN_REVIEW.md finding #1: the worker thread
    (app/worker.py) and the APScheduler thread (app/services/scheduler.py) both call
    ``ContentService.generate`` -> ``append_audit`` on separate sessions. A read-then-insert
    append lets the second writer read the same prev hash before the first commits, which
    ``verify_chain`` rejects.
    """
    from concurrent.futures import ThreadPoolExecutor

    from app.db import get_engine

    engine = get_engine()
    iterations = 100  # Increased to reliably trigger race with many concurrent appends

    def writer(thread_id: int):
        for i in range(iterations):
            with Session(engine) as s:
                append_audit(s, actor=f"thread_{thread_id}", action="concurrent",
                             detail={"i": i, "thread": thread_id})
                s.commit()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(writer, range(2)))

    with Session(engine) as s:
        ok, n, bad = verify_chain(s)
    assert ok, f"hash chain broke at row {bad}"
    assert n == 2 * iterations, f"expected {2 * iterations} rows, got {n}"
    print(f"Concurrent append test passed: {n} rows verified, chain intact")
