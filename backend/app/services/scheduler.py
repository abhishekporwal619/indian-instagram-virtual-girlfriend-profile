"""Draft scheduler (GUARDRAILS H4; ARCHITECTURE section 5 step 7).

Generates DRAFTS on a per-persona cadence. It NEVER publishes, replies, or comments.
Auto-approve does not exist. Conservative default cadence: one draft every 3 days.

Every run is persisted as a durable Job row plus a ScheduleRun record
(APP_INTEGRATION_PLAN.md section 4). Auto-approve and publishing remain absent.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlmodel import Session, select

from ..audit import append_audit
from ..config import get_settings
from ..db import read_automation_mode, read_scheduler_armed
from ..models import Job, Persona, ScheduleRun
from .content_service import ContentService, KilledError, PipelineError, _engine

log = logging.getLogger("studio.scheduler")

DEFAULT_EVERY_DAYS = 3
DEFAULT_TIME = "09:00"


def cadence_clock(cadence: dict | None) -> tuple[int, int]:
    """(hour, minute) from a persona cadence, falling back to DEFAULT_TIME."""
    raw = str((cadence or {}).get("time") or DEFAULT_TIME)
    try:
        parsed = datetime.strptime(raw.strip(), "%H:%M")
    except ValueError:
        parsed = datetime.strptime(DEFAULT_TIME, "%H:%M")
    return parsed.hour, parsed.minute


def next_clock_slot(hour: int, minute: int, now: datetime | None = None) -> datetime:
    """Next UTC occurrence of hh:mm (today if still ahead, else tomorrow)."""
    now = now or datetime.now(UTC)
    slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if slot <= now:
        slot += timedelta(days=1)
    return slot


def scheduler_armed() -> bool:
    """Effective arming switch (decision C7).

    The operator's persisted choice wins; ``STUDIO_ARM_SCHEDULER`` is only the shipped
    default. Callers must use this instead of reading the setting directly, or the
    Arm button in the Schedule tab would disagree with what the jobs actually do.
    """
    return read_scheduler_armed(bool(get_settings().arm_scheduler))


class SchedulerService:
    def __init__(self):
        self.scheduler = BackgroundScheduler(timezone="UTC")
        self.content = ContentService()
        self._started = False

    def _job_name(self, slug: str) -> str:
        return f"drafts:{slug}"

    def sync_jobs(self, session: Session | None = None) -> list[str]:
        """Create/refresh one draft job per active persona. Returns the job ids.

        A job only exists when the persona is ``active`` *and* its cadence is
        enabled — ``enabled: false`` used to be cosmetic, so disabling a cadence
        changed nothing once a job was armed. Jobs are registered paused
        (``next_run_time=None``) unless the operator has armed the scheduler
        (``POST /api/system/scheduler {armed: true, confirm: true}``, or
        ``STUDIO_ARM_SCHEDULER=true`` as the shipped default); when armed they first
        fire at the persona's configured ``time`` (UTC), not at whatever clock time
        the process happened to start on.
        """
        own = session is None
        if own:
            session = Session(_engine())
        arm = scheduler_armed()
        try:
            personas = session.exec(select(Persona)).all()
            wanted = set()
            for p in personas:
                cadence = p.cadence or {}
                if p.status != "active" or cadence.get("enabled", True) is False:
                    self._remove(p.slug)
                    continue
                try:
                    days = max(1, int(cadence.get("every_days", DEFAULT_EVERY_DAYS)))
                except (TypeError, ValueError):
                    days = DEFAULT_EVERY_DAYS
                hour, minute = cadence_clock(cadence)
                job_id = self._job_name(p.slug)
                wanted.add(job_id)
                trigger = IntervalTrigger(
                    days=days,
                    start_date=next_clock_slot(hour, minute) if arm else None,
                )
                extra = {} if arm else {"next_run_time": None}
                self.scheduler.add_job(
                    self._run_job,
                    trigger,
                    id=job_id,
                    kwargs={"slug": p.slug},
                    replace_existing=True,
                    max_instances=1,
                    coalesce=True,
                    **extra,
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

    def job_state(self, slug: str) -> dict:
        """Live state of the persona's draft job straight from APScheduler.

        Never a projection: if the job does not exist, or was registered paused
        (``next_run_time=None``), ``next_run`` is ``None`` and the caller must not
        claim a scheduled run is imminent.
        """
        job = self.scheduler.get_job(self._job_name(slug))
        if job is None:
            return {"exists": False, "paused": False, "next_run": None}
        return {
            "exists": True,
            "paused": job.next_run_time is None,
            "next_run": job.next_run_time.isoformat() if job.next_run_time else None,
        }

    def _run_job(self, slug: str, trigger: str = "cron") -> None:
        """Run a draft job and persist both a durable Job and a ScheduleRun row.

        ``trigger == 'cron'`` is gated by the operator-selected mode. ``manual`` mode
        suppresses unattended draft generation; the operator can still use
        ``/schedule/run`` (trigger ``manual``). Neither mode ever publishes without
        an explicit approval (GUARDRAILS H4).
        """
        if trigger == "cron" and read_automation_mode() == "manual":
            log.info("automation mode is manual; skipping scheduled drafts for %s", slug)
            with Session(_engine()) as session:
                append_audit(
                    session,
                    actor="system:scheduler",
                    action="scheduler_skipped_mode",
                    subject_type="persona",
                    subject_id=slug,
                    detail={"mode": "manual", "trigger": trigger},
                )
                session.commit()
            return

        s = get_settings()
        if s.global_kill_switch:
            log.warning("global kill switch ON; skipping draft job for %s", slug)
            return

        with Session(_engine()) as session:
            persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
            if not persona or persona.status == "killed":
                log.warning("persona %s killed; skipping", slug)
                return
            persona_id = persona.id

        # One durable Job per run: the schedule history is auditable and survives
        # process restarts just like user-submitted work.
        started = datetime.now(UTC)
        job = Job(
            kind="schedule",
            actor="system:scheduler",
            payload={"slug": slug},
            status="running",
            created_at=started,
        )
        with Session(_engine()) as session:
            session.add(job)
            session.commit()
            job_id = job.id

        items_created = 0
        errors: list[str] = []
        ok = True
        try:
            self.content.generate(slug, "caption", actor="system:scheduler")
            items_created += 1
            self.content.generate(slug, "image", actor="system:scheduler")
            items_created += 1
        except (KilledError, PipelineError) as exc:
            ok = False
            errors.append(f"{type(exc).__name__}: {exc}")
        except Exception as exc:  # unexpected failures still get recorded
            ok = False
            errors.append(f"{type(exc).__name__}: {exc}")

        finished = datetime.now(UTC)
        with Session(_engine()) as session:
            persisted = session.get(Job, job_id)
            if persisted:
                persisted.status = "done" if ok else "error"
                persisted.result = {"items_created": items_created}
                persisted.error = "; ".join(errors) or None
                persisted.finished_at = finished
                session.add(persisted)
            session.add(ScheduleRun(
                id=f"schedule:{slug}:{finished.timestamp()}",
                persona_id=persona_id,
                job_id=job_id,
                trigger=trigger,
                started_at=started,
                finished_at=finished,
                items_created=items_created,
                ok=ok,
                error="; ".join(errors) or None,
            ))
            session.commit()
        log.info("scheduler: run %s ok=%s items=%s job=%s", slug, ok, items_created, job_id)

    def run_now(self, slug: str) -> None:
        """Run one immediate draft pass from the UI (trigger=manual)."""
        self._run_job(slug, trigger="manual")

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
        jobs = [
            {
                "id": j.id,
                # APScheduler treats next_run_time=None as PAUSED: the job is registered
                # but will never fire. Report that fact instead of a bare "running".
                "next_run": j.next_run_time.isoformat() if j.next_run_time else None,
                "armed": j.next_run_time is not None,
            }
            for j in self.scheduler.get_jobs()
        ]
        armed = sum(1 for j in jobs if j["armed"])
        return {
            "running": self._started,
            "armed_jobs": armed,
            "registered_jobs": len(jobs),
            "will_fire": bool(self._started and armed),
            "jobs": jobs,
        }
