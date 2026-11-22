"""Local worker queue (ARCHITECTURE §3). One background thread; jobs run in submission order.

Deliberately dependency-free (stdlib only) so the studio has no external broker to operate.
Each job records status/result/error for the dashboard's job view.

**NOTE: JOB STORE IS EPHEMERAL.** The ``_jobs`` dict lives in a single daemon thread and is
not persisted anywhere. Every job is lost on restart. The /jobs and /jobs/{id} endpoints reflect
only the current process state. This is by design — the studio does not require durable job
tracking; the audit log (append_audit) is the source of truth for generation events.
"""

from __future__ import annotations

import queue
import threading
import uuid
from typing import Callable


class Worker:
    def __init__(self):
        self._q: queue.Queue = queue.Queue()
        self._jobs: dict[str, dict] = {}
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

    def submit(self, fn: Callable, **kwargs) -> str:
        job_id = uuid.uuid4().hex
        with self._lock:
            self._jobs[job_id] = {"id": job_id, "status": "queued", "result": None, "error": None}
        self._q.put((job_id, fn, kwargs))
        return job_id

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                job_id, fn, kwargs = self._q.get(timeout=0.5)
            except queue.Empty:
                continue
            with self._lock:
                self._jobs[job_id]["status"] = "running"
            try:
                result = fn(**kwargs)
                with self._lock:
                    self._jobs[job_id].update(status="done", result=result)
            except Exception as exc:  # noqa: BLE001 - record everything
                with self._lock:
                    self._jobs[job_id].update(status="error", error=f"{type(exc).__name__}: {exc}")

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            return dict(self._jobs.get(job_id, {})) or None

    def list_jobs(self, limit: int = 50) -> list[dict]:
        """Return the last N jobs from the in-memory store.

        NOTE: These jobs are ephemeral and will be lost on restart. See module docstring.
        """
        with self._lock:
            items = list(self._jobs.values())
        return items[-limit:]


worker = Worker()
