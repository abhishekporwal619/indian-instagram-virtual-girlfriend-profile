"""Local worker queue (ARCHITECTURE §3). One background thread; jobs run in submission order.

No external broker is required: one daemon thread consumes a stdlib queue.

Each job is recorded in the durable ``Job`` table (status/result/error), so it survives
process restarts and is visible to the job monitor and schedule history.

PHASE 2: Now using durable Job table (APP_INTEGRATION_PLAN.md). Jobs persist across restarts.

Reliability rule: the consumer thread must never die. A DB error while flipping a job's
status (locked SQLite file, engine disposed by a restore, table missing mid-migration) used
to escape ``_loop`` and kill the thread silently — every later job then stayed ``queued``
forever while the API kept returning 200. Status bookkeeping failures are logged and
skipped; only the job's own failure is recorded as ``status="error"``.
"""

from __future__ import annotations

import logging
import queue
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from sqlmodel import Session, select

from app.db import get_engine
from app.models import Job

log = logging.getLogger(__name__)


def _session() -> Session:
    """Get a new database session."""
    return Session(get_engine())


def _job_out(job: Job) -> dict:
    return {
        "id": job.id,
        "kind": job.kind,
        "actor": job.actor,
        "payload": job.payload,
        "status": job.status,
        "progress": job.progress,
        "error": job.error,
        "result": job.result,
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


class Worker:
    def __init__(self):
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="studio-worker", daemon=True)
        self._thread.start()

    def shutdown(self, wait: bool = False) -> None:
        self._stop.set()
        if wait and self._thread:
            self._thread.join(timeout=10)

    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def status(self) -> dict:
        """Observable state for /api/health — a dead consumer means jobs never progress."""
        return {
            "alive": self.is_alive(),
            "queued_approx": self._q.qsize(),
            "thread": getattr(self._thread, "name", None),
        }

    def submit(self, fn: Callable, **kwargs) -> str:
        """Submit a job and return its ID.

        Returns a durable job ID that persists in the database.
        """
        job_id = uuid.uuid4().hex
        actor = kwargs.get("actor", "user")
        payload = {
            key: value
            for key, value in kwargs.items()
            if key in {"persona_slug", "kind", "prompt", "batch_size"}
        }
        with self._lock:
            with _session() as session:
                session.add(Job(
                    id=job_id,
                    kind=payload.get("kind", "generate"),
                    actor=actor,
                    payload=payload,
                    status="queued",
                ))
                session.commit()

        self._q.put((job_id, fn, kwargs))
        return job_id

    def _update(self, job_id: str, **fields: Any) -> None:
        """Write job fields in their own session. Raises on DB failure — caller decides."""
        with self._lock:
            with _session() as session:
                job = session.get(Job, job_id)
                if job:
                    for key, value in fields.items():
                        setattr(job, key, value)
                    session.commit()

    def _update_quietly(self, job_id: str, **fields: Any) -> None:
        """Best-effort status bookkeeping: never let a DB hiccup kill the consumer."""
        try:
            self._update(job_id, **fields)
        except Exception:  # noqa: BLE001 - bookkeeping must not stop the queue
            log.exception("worker could not update job %s (%s); continuing",
                          job_id, fields.get("status"))

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                job_id, fn, kwargs = self._q.get(timeout=0.5)
            except queue.Empty:
                continue

            self._update_quietly(job_id, status="running")

            try:
                result = fn(**kwargs)
            except Exception as exc:  # noqa: BLE001 - record the job's own failure
                self._update_quietly(
                    job_id,
                    status="error",
                    error=f"{type(exc).__name__}: {exc}",
                    finished_at=datetime.now(timezone.utc),
                )
            else:
                self._update_quietly(
                    job_id,
                    status="done",
                    result=result,
                    finished_at=datetime.now(timezone.utc),
                )

    def get(self, job_id: str) -> dict | None:
        """Get job status from durable store."""
        with _session() as session:
            job = session.get(Job, job_id)
            return _job_out(job) if job else None

    def list_jobs(self, limit: int = 50) -> list[dict]:
        """Return the last N jobs from the durable store.

        PHASE 2: These jobs persist across restarts.
        """
        with _session() as session:
            jobs = session.exec(
                select(Job).order_by(Job.created_at.desc()).limit(limit)
            ).all()
            return [_job_out(job) for job in jobs]


worker = Worker()