"""Core studio API — personas, generation, content, approval, publish, inbox, audit, metrics.

Every route is mounted under ``/api`` (see app.main). Long-lived singletons (worker,
scheduler, content service) live on ``request.app.state`` so tests can monkeypatch the
module-level objects in app.main before the app starts.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from sqlmodel import Session, select

from ..audit import append_audit, verify_chain
from ..config import get_settings, reload_settings
from ..db import persist_kill_switch, read_kill_switch
from ..models import ApprovalQueue, AuditLog, ContentItem, Persona
from ..schemas import (ApprovalDecision, BatchApproval, BatchApprovalConfirmation, BatchWarning,
                       EditCaptionRequest, GenerateRequest, KillSwitch, MetricRow, PersonaCreate,
                       PersonaOut)
from ..services import approval as approval_svc
from ..services import inbound as inbound_svc
from ..services import publisher as publisher_svc
from ..services.content_service import _engine
from ..services.content_service import ContentService, PipelineError, KilledError

router = APIRouter(prefix="/api", tags=["core"])


def _content_out(i: ContentItem) -> dict:
    detail = i.detail or {}
    return {
        "id": i.id, "persona_id": i.persona_id, "kind": i.kind, "status": i.status,
        "caption": i.caption, "consistency_score": i.consistency_score,
        "score_breakdown": detail.get("score_breakdown", {}),
        "violations": detail.get("violations", []),
        "disclosure": i.disclosure, "disclosure_label_path": i.disclosure_label_path,
        "payload_path": i.payload_path, "seed": i.seed,
        "model_hash": i.model_hash, "created_at": i.created_at.isoformat(),
        "published_as": i.published_as, "c2pa_path": i.c2pa_path,
        "edited_from_id": i.edited_from_id, "edit_count": i.edit_count,
    }

# --------------------------------------------------------------------------- meta
@router.get("/health")
def health(request: Request):
    scheduler = request.app.state.scheduler
    return {
        "status": "ok",
        "dry_run": get_settings().dry_run,
        "global_kill_switch": read_kill_switch(),
        "feature_video": get_settings().feature_video,
        "consistency_threshold": get_settings().consistency_threshold,
        "llm_model": get_settings().llm_model,
        "llm_base_url": get_settings().llm_base_url,
        "comfy_base_url": get_settings().comfy_base_url,
        "scheduler": scheduler.status(),
    }


@router.post("/admin/reload")
def reload():
    reload_settings()
    return {"ok": True}


# --------------------------------------------------------------------------- personas
@router.get("/personas", response_model=list[PersonaOut])
def list_personas():
    with Session(_engine()) as session:
        rows = session.exec(select(Persona)).all()
        return [PersonaOut(id=p.id, slug=p.slug, display_name=p.display_name,
                           account_handle=p.account_handle, status=p.status,
                           disclosure_line=p.disclosure_line, bio=p.bio) for p in rows]


@router.post("/personas", response_model=PersonaOut)
def create_persona(body: PersonaCreate):
    with Session(_engine()) as session:
        if session.exec(select(Persona).where(Persona.slug == body.slug)).first():
            raise HTTPException(409, "persona slug already exists")
        p = Persona(**body.model_dump())
        session.add(p)
        session.commit()
        session.refresh(p)
        # S8 / H3: persona creation is an audited state change; the schema validator
        # has already refused any bio without its disclosure line.
        append_audit(session, actor="user", action="persona_create", subject_type="persona",
                     subject_id=p.id, payload={"slug": p.slug, "display_name": p.display_name})
        session.commit()
        return PersonaOut(id=p.id, slug=p.slug, display_name=p.display_name,
                          account_handle=p.account_handle, status=p.status,
                          disclosure_line=p.disclosure_line, bio=p.bio)


@router.post("/kill-switch")
def set_kill_switch(body: KillSwitch):
    """Global and/or per-persona kill switch. Halts generation, scheduling, publishing."""
    with Session(_engine()) as session:
        if body.global_kill is not None:
            # Persist first (GUARDRAILS H5), then sync the in-process cache so all four
            # read sites (content_service/inbound/publisher/scheduler) see it immediately.
            persist_kill_switch(body.global_kill)
            get_settings().global_kill_switch = body.global_kill
            from ..audit import append_audit

            append_audit(session, actor="user", action="kill_switch", subject_type="system",
                         subject_id="global", payload={"global_kill": body.global_kill})
        if body.persona_slug:
            p = session.exec(select(Persona).where(Persona.slug == body.persona_slug)).first()
            if not p:
                raise HTTPException(404, "persona not found")
            p.status = "killed" if body.kill else "active"
            from ..audit import append_audit

            append_audit(session, actor="user", action="kill_switch", subject_type="persona",
                         subject_id=p.id, payload={"status": p.status})
        session.commit()
    return {"global_kill_switch": read_kill_switch()}


# --------------------------------------------------------------------------- generate
@router.post("/generate")
def generate(body: GenerateRequest, request: Request):
    """Queue generation as a durable job; never block the request on model work."""
    settings = get_settings()
    if body.kind == "video" and not settings.feature_video:
        raise HTTPException(
            status_code=400,
            detail="video module is disabled (FEATURE_VIDEO off; docs/LOCAL_STACK.md §5)",
        )

    worker = request.app.state.worker
    content_svc = request.app.state.content_svc

    if body.kind == "video":
        def run_video(persona_slug: str, kind: str, prompt: str | None,
                      batch_size: int, actor: str) -> dict:
            """D2: Ken-Burns fallback as kind `video`, produced from a local still."""
            from ..services.video_fallback import ken_burns

            ids = content_svc.generate(persona_slug, "image", prompt, batch_size=1, actor=actor)
            if not ids:
                raise RuntimeError("video generation failed: no source image was produced")
            with Session(_engine()) as session:
                item = session.get(ContentItem, ids[0])
                if item is None or not item.payload_path:
                    raise RuntimeError("video generation failed: source image has no asset path")
                caption, payload_path = item.caption or "", item.payload_path
            source = settings.assets_dir.parent / payload_path
            if not source.exists():
                raise RuntimeError(f"source image missing on disk: {source}")

            out_dir = settings.assets_dir / "personas" / persona_slug / "generated"
            out_dir.mkdir(parents=True, exist_ok=True)
            out = out_dir / f"{ids[0]}_video.mp4"
            video = ken_burns([source], out, caption=caption, label="AI-GENERATED")
            return {"video_path": str(video), "label": "AI-GENERATED", "source_ids": ids}

        job_id = worker.submit(
            run_video, persona_slug=body.persona_slug, kind="video",
            prompt=body.prompt, batch_size=body.batch_size, actor="user",
        )
    else:
        job_id = worker.submit(
            content_svc.generate,
            persona_slug=body.persona_slug, kind=body.kind,
            prompt=body.prompt, batch_size=body.batch_size, actor="user",
        )
    return {"job_id": job_id, "status": "queued"}


@router.get("/jobs/{job_id}")
def job_status(job_id: str, request: Request):
    """Return the job's current state without blocking.

    The ``Worker`` uses the terminal statuses ``"done"`` and ``"error"`` (see worker.py); the client is
    expected to poll. A server-side wait here would hold a request thread for the whole generation
    and, if written against the wrong status names, spin forever.

    Jobs are persisted in the `jobs` table (see worker.py). Historical jobs remain visible
    after a restart; terminal statuses are ``"done"`` and ``"error"``.
    """
    job = request.app.state.worker.get(job_id)
    if not job:
        raise HTTPException(404, "unknown job")
    return job


@router.get("/jobs")
def jobs(request: Request, limit: int = 50):
    """List the last N jobs from the durable job store (`jobs` table).

    Job history survives restarts; see worker.py for persistence details.
    """
    return request.app.state.worker.list_jobs(limit)


# --------------------------------------------------------------------------- content
@router.get("/content")
def list_content(status: str | None = None, persona_slug: str | None = None, limit: int = 100):
    with Session(_engine()) as session:
        q = select(ContentItem)
        if status:
            q = q.where(ContentItem.status == status)
        if persona_slug:
            p = session.exec(select(Persona).where(Persona.slug == persona_slug)).first()
            if p:
                q = q.where(ContentItem.persona_id == p.id)
        q = q.order_by(ContentItem.created_at.desc()).limit(limit)
        return [_content_out(i) for i in session.exec(q).all()]


@router.get("/content/{content_id}")
def get_content(content_id: str):
    with Session(_engine()) as session:
        item = session.get(ContentItem, content_id)
        if not item:
            raise HTTPException(404, "not found")
        return _content_out(item)


# --------------------------------------------------------------------------- content edit lineage (ST-15 Phase 3)
@router.post("/content/{content_id}/edit")
def edit_content_caption(content_id: str, body: EditCaptionRequest):
    """Edit a caption for a content item.

    Creates a NEW ContentItem version row with lineage fields (edited_from_id, edit_count).
    The original item is never mutated — it remains readable via the lineage endpoint.

    GUARDRAILS H3/H4: This is an edit action, not a publish action. The edited item
    must still pass disclosure and approval gates before publishing.
    """
    # One session for the whole operation: the new row, its audit entry and its
    # approval-queue row commit atomically. Never commit a detached object here.
    with Session(_engine()) as session:
        try:
            new_item = ContentService().edit_caption(content_id, body.caption, actor="user",
                                                     session=session)
            session.commit()
        except approval_svc.ApprovalError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"id": new_item.id, "status": new_item.status,
                "caption": new_item.caption, "edited_from_id": new_item.edited_from_id,
                "edit_count": new_item.edit_count}


@router.get("/content/{content_id}/lineage")
def get_content_lineage(content_id: str):
    """Get the edit lineage for a content item.

    Returns all versions of the content item, showing the evolution from the original
    through all edits. The original item is always at the root (edited_from_id is null).
    """
    with Session(_engine()) as session:
        current = session.get(ContentItem, content_id)
        if not current:
            raise HTTPException(404, "content item not found")

        # Walk up to the root so the endpoint works for ANY version in a chain.
        chain = []
        seen = set()
        node = current
        while node is not None and node.id not in seen:
            seen.add(node.id)
            chain.append(node)
            node = session.get(ContentItem, node.edited_from_id) if node.edited_from_id else None
        # Collect the whole family, not just ancestors: querying the original must
        # show every edit made from it, including later versions in the chain.
        children_by_parent: dict[str | None, list[ContentItem]] = {}
        for row in session.exec(select(ContentItem)).all():
            children_by_parent.setdefault(row.edited_from_id, []).append(row)
        family = {root_item.id: root_item for root_item in chain}
        frontier = [chain[-1]]  # chain[-1] is the lineage root
        while frontier:
            parent = frontier.pop(0)
            for child in children_by_parent.get(parent.id, []):
                if child.id not in family:
                    family[child.id] = child
                    frontier.append(child)
        versions = sorted(family.values(),
                          key=lambda i: (i.edit_count, i.created_at, i.id))

        def version_out(item: ContentItem) -> dict:
            detail = item.detail or {}
            return {
                "id": item.id,
                "kind": item.kind,
                "caption": item.caption,
                "status": item.status,
                "created_at": item.created_at.isoformat(),
                "edit_count": item.edit_count,
                "edited_from_id": item.edited_from_id,
                "score_breakdown": detail.get("score_breakdown", {}),
                "violations": detail.get("violations", []),
            }

        root = versions[0]
        return {
            "original": version_out(root),
            "versions": [version_out(v) for v in versions[1:]],
            "edit_count": len(versions) - 1,
            "original_id": root.id,
            "requested_id": content_id,
        }


# --------------------------------------------------------------------------- approval
@router.get("/approval-queue")
def approval_queue(persona_slug: str | None = None):
    with Session(_engine()) as session:
        return approval_svc.pending_items(session, persona_slug)


@router.post("/approve")
def approve(body: ApprovalDecision):
    with Session(_engine()) as session:
        try:
            item = approval_svc.decide(session, body.content_item_id, body.decision,
                                       note=body.note, actor="user", batch_id=body.batch_id)
            session.commit()
        except approval_svc.ApprovalError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": item.id, "status": item.status}


@router.post("/batch-approve")
def batch_approve(body: BatchApproval):
    with Session(_engine()) as session:
        result = approval_svc.batch_decide(session, body.content_item_ids, body.decision,
                                           note=body.note, actor="user")
        session.commit()
        return result


@router.post("/batch-approve/confirm")
def confirm_batch_approval(body: BatchApprovalConfirmation):
    """Final confirmation endpoint for batch approval/reject (after preview)."""
    with Session(_engine()) as session:
        result = approval_svc.batch_decide(session, body.content_item_ids, body.decision,
                                           note=body.note, actor="user")
        session.commit()
        return result


@router.post("/batch-approve/warn")
def warn_batch_approval(body: BatchWarning):
    """Warn on large batch operations (>10 items); a separate confirm call proceeds."""
    batch_size = len(body.content_item_ids)
    if batch_size > 10:
        return {
            "warning": f"Large batch operation: {batch_size} items selected. "
                       f"Please review carefully before proceeding. "
                       f"Use /batch-approve/confirm to proceed.",
            "batch_size": batch_size,
            "decision": body.decision,
        }
    return {"warning": None, "proceed": True}


# --------------------------------------------------------------------------- publish
@router.post("/publish/{content_id}")
def publish(content_id: str):
    with Session(_engine()) as session:
        try:
            result = publisher_svc.publish(session, content_id, actor="user")
            session.commit()
        except publisher_svc.PublishError as exc:
            raise HTTPException(400, str(exc)) from exc
        return result


# --------------------------------------------------------------------------- inbox
@router.get("/inbox")
def inbox(persona_slug: str | None = None):
    with Session(_engine()) as session:
        personas = session.exec(select(Persona)).all()
        out = []
        for p in personas:
            if persona_slug and p.slug != persona_slug:
                continue
            out.append({"persona": p.slug, "items": inbound_svc.fetch_inbox(session, p)})
        return out


@router.post("/inbox/suggest-reply")
def suggest_reply(persona_slug: str, text: str):
    with Session(_engine()) as session:
        p = session.exec(select(Persona).where(Persona.slug == persona_slug)).first()
        if not p:
            raise HTTPException(404, "persona not found")
        item = inbound_svc.suggest_reply(session, p, text)
        session.commit()
        return {"id": item.id, "draft": item.caption, "status": item.status}


# --------------------------------------------------------------------------- audit
@router.get("/audit")
def audit(limit: int = 200):
    with Session(_engine()) as session:
        rows = session.exec(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
        return [{
            "id": r.id, "ts": r.ts.isoformat(), "actor": r.actor, "action": r.action,
            "subject_type": r.subject_type, "subject_id": r.subject_id,
            "payload_hash": r.payload_hash, "row_hash": r.row_hash, "detail": r.detail,
        } for r in rows]


@router.get("/audit/verify")
def audit_verify():
    with Session(_engine()) as session:
        ok, count, bad = verify_chain(session)
        return {"ok": ok, "rows": count, "first_bad_id": bad}


@router.get("/provenance")
def provenance():
    """Dangling payload paths + image items still missing a c2pa sidecar path."""
    from ..services.provenance import provenance_report

    with Session(_engine()) as session:
        return provenance_report(session)


# --------------------------------------------------------------------------- metrics
@router.get("/metrics")
def metrics():
    """Content quality / consistency / approval throughput ONLY (H6 — no addiction proxies)."""
    with Session(_engine()) as session:
        items = session.exec(select(ContentItem)).all()
        queued = session.exec(select(ApprovalQueue)).all()
        scores = [i.consistency_score for i in items if i.consistency_score is not None]
        audit_rows = len(session.exec(select(AuditLog)).all())
        return [
            MetricRow(metric="content_total", value=float(len(items))).model_dump(),
            MetricRow(metric="content_published", value=float(
                sum(1 for i in items if i.status == "published"))).model_dump(),
            MetricRow(metric="content_rejected", value=float(
                sum(1 for i in items if i.status == "rejected"))).model_dump(),
            MetricRow(metric="consistency_mean",
                      value=float(sum(scores) / len(scores)) if scores else 0.0).model_dump(),
            MetricRow(metric="consistency_min", value=float(min(scores)) if scores else 0.0).model_dump(),
            MetricRow(metric="approval_throughput",
                      value=float(sum(1 for q in queued if q.status in {"approved", "rejected"}))).model_dump(),
            MetricRow(metric="approval_pending",
                      value=float(sum(1 for q in queued if q.status == "pending"))).model_dump(),
            MetricRow(metric="audit_rows", value=float(audit_rows)).model_dump(),
        ]


# =============================================================================
# Schedule Cadence API (Phase 4)
# =============================================================================

from datetime import datetime, timedelta, timezone


def _cadence(persona):
    """Normalise a persona's cadence JSON into (enabled, every_days, HH:MM)."""
    from ..services.scheduler import DEFAULT_EVERY_DAYS

    cadence = persona.cadence or {}
    try:
        days = int(cadence.get("every_days", DEFAULT_EVERY_DAYS))
    except (TypeError, ValueError):
        days = DEFAULT_EVERY_DAYS
    days = max(1, days)
    hhmm = str(cadence.get("time", "09:00"))
    try:
        datetime.strptime(hhmm, "%H:%M")
    except ValueError:
        hhmm = "09:00"
    return bool(cadence.get("enabled", True)), days, hhmm


def _next_run(days: int, hhmm: str, *, now=None) -> str:
    """Server-computed next slot for the cadence (no client-side guessing)."""
    now = now or datetime.now(timezone.utc)
    hour, minute = (int(part) for part in hhmm.split(":"))
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    while candidate.toordinal() % days != 0:
        candidate += timedelta(days=1)
    return candidate.isoformat()


def _schedule_out(persona) -> dict:
    enabled, days, hhmm = _cadence(persona)
    return {
        "slug": persona.slug,
        "display_name": persona.display_name,
        "enabled": enabled,
        "every_days": days,
        "time": hhmm,
        "next_run": _next_run(days, hhmm) if enabled else None,
    }


def _validated_cadence_changes(body: dict) -> dict:
    if not isinstance(body, dict):
        raise HTTPException(422, "cadence body must be a JSON object")
    changes = {}
    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            raise HTTPException(422, "enabled must be a boolean")
        changes["enabled"] = body["enabled"]
    if "every_days" in body:
        try:
            days = int(body["every_days"])
        except (TypeError, ValueError):
            raise HTTPException(422, "every_days must be an integer between 1 and 30")
        if not 1 <= days <= 30:
            raise HTTPException(422, "every_days must be between 1 and 30")
        changes["every_days"] = days
    if "time" in body:
        hhmm = str(body["time"])
        try:
            datetime.strptime(hhmm, "%H:%M")
        except ValueError:
            raise HTTPException(422, "time must be HH:MM (24-hour)")
        changes["time"] = hhmm
    return changes


def _active_persona(session, slug: str):
    return session.exec(select(Persona).where(Persona.slug == slug)).first()


@router.get("/schedules")
def get_schedules():
    """Cadence + server-computed next-run preview for active personas."""
    with Session(_engine()) as session:
        personas = session.exec(
            select(Persona).where(Persona.status == "active")
        ).all()
        return [_schedule_out(p) for p in personas]


@router.get("/schedules/{slug}")
def get_schedule(slug: str):
    with Session(_engine()) as session:
        persona = _active_persona(session, slug)
        if not persona or persona.status != "active":
            raise HTTPException(404, f"Persona {slug} not found or not active")
        return _schedule_out(persona)


@router.patch("/schedules/{slug}")
def update_schedule(slug: str, body: dict):
    changes = _validated_cadence_changes(body)
    with Session(_engine()) as session:
        persona = _active_persona(session, slug)
        if not persona or persona.status != "active":
            raise HTTPException(404, f"Persona {slug} not found or not active")
        persona.cadence = {**(persona.cadence or {}), **changes}
        session.add(persona)
        session.commit()
        session.refresh(persona)
        return _schedule_out(persona)


@router.post("/schedule/run")
def run_schedule_now(request: Request):
    """Manual scheduler pass. Creates drafts only; never publishes."""
    from ..config import get_settings

    if get_settings().global_kill_switch:
        raise HTTPException(403, "Generation halted: global kill switch is active (H1/H5)")

    scheduler = request.app.state.scheduler
    with Session(_engine()) as session:
        personas = session.exec(
            select(Persona).where(Persona.status == "active")
        ).all()
        slugs = [p.slug for p in personas]

    runs = []
    for slug in slugs:
        try:
            scheduler.run_now(slug)
            runs.append({
                "slug": slug,
                "status": "queued",
                "message": "Draft job executed; drafts only, no publishing.",
            })
        except Exception as exc:
            runs.append({
                "slug": slug,
                "status": "error",
                "message": f"{type(exc).__name__}: {exc}",
            })
    return {
        "runs": runs,
        "message": "Schedule run initiated. Drafts only - no publishing.",
    }


@router.get("/schedule/runs")
def get_schedule_runs():
    """Run history from ScheduleRun (newest first, bounded)."""
    from ..models import ScheduleRun

    with Session(_engine()) as session:
        runs = session.exec(
            select(ScheduleRun).order_by(ScheduleRun.started_at.desc())
        ).all()[:50]
        return [
            {
                "id": run.id,
                "persona_id": run.persona_id,
                "job_id": run.job_id,
                "trigger": run.trigger,
                "started_at": run.started_at.isoformat() if run.started_at else None,
                "finished_at": run.finished_at.isoformat() if run.finished_at else None,
                "items_created": run.items_created,
                "ok": run.ok,
                "error": run.error,
            }
            for run in runs
        ]
