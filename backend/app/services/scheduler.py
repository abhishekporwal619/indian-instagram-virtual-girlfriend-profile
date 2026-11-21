"""Draft scheduler (GUARDRAILS H4; ARCHITECTURE §5 step 7).

Generates DRAFTS on a per-persona cadence. It NEVER publishes, replies, or comments.
Auto-approve does not exist. Conservative default cadence: one draft every 3 days.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlmodel import Session, select

from ..config import get_settings
from ..models import Persona
from .content_service import ContentService, KilledError, PipelineError, _engine

log = logging.getLogger("studio.scheduler")

DEFAULT_EVERY_DAYS = 3


class SchedulerService:
    def __init__(self):
        self.scheduler = BackgroundScheduler(timezone="UTC")
        self.content = ContentService()
        self._started = False

    def _job_name(self, slug: str) -> str:
        return f"drafts:{slug}"

    def sync_jobs(self, session: Session | None = None) -> list[str]:
        """Create/refresh one draft job per active persona. Returns the job ids."""
        own = session is None
        if own:
            session = Session(_engine())
        try:
            personas = session.exec(select(Persona)).all()
            wanted = set()
            for p in personas:
                if p.status != "active":
                    self._remove(p.slug)
                    continue
                days = int((p.cadence or {}).get("every_days", DEFAULT_EVERY_DAYS))
                job_id = self._job_name(p.slug)
                wanted.add(job_id)
                self.scheduler.add_job(
                    self._run_job,
                    IntervalTrigger(days=max(1, days)),
                    id=job_id,
                    kwargs={"slug": p.slug},
                    replace_existing=True,
                    max_instances=1,
                    coalesce=True,
                    next_run_time=None,
                )
            # drop jobs for removed personas
            for job in list(self.scheduler.get_jobs()):
                if job.id not in wanted and job.id.startswith("drafts:"):
                    job.remove()
            return sorted(wanted)
        finally:
            if own:
                session.close()

    def _remove(self, slug: str) -> None:
        try:
            self.scheduler.remove_job(self._job_name(slug))
        except Exception:
            pass

    def _run_job(self, slug: str) -> None:
        s = get_settings()
        if s.global_kill_switch:
            log.warning("global kill switch ON; skipping draft job for %s", slug)
            return
        try:
            with Session(_engine()) as session:
                persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
                if not persona or persona.status == "killed":
                    log.warning("persona %s killed; skipping", slug)
                    return
            # drafts only: one caption + one image, both land in the approval queue
            self.content.generate(slug, "caption", actor="system:scheduler")
            self.content.generate(slug, "image", actor="system:scheduler")
            log.info("draft job ran for %s", slug)
        except KilledError as exc:
            log.warning("draft job halted: %s", exc)
        except PipelineError as exc:
            log.error("draft job failed for %s: %s", slug, exc)

    def start(self) -> None:
        if self._started:
            return
        with Session(_engine()) as session:
            self.sync_jobs(session)
        self.scheduler.start()
        self._started = True

    def shutdown(self) -> None:
        if self._started:
            self.scheduler.shutdown(wait=False)
            self._started = False

    def status(self) -> dict:
        return {
            "running": self._started,
            "jobs": [
                {"id": j.id, "next_run": j.next_run_time.isoformat() if j.next_run_time else None}
                for j in self.scheduler.get_jobs()
            ],
        }
