"""FastAPI application — studio backend (docs/ARCHITECTURE.md §3, §5)."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session, select

from .audit import verify_chain
from .config import get_settings, reload_settings
from .db import init_db, persist_kill_switch, read_kill_switch
from .models import (CONTENT_STATUS, AccountCredential, ApprovalQueue, AuditLog, ContentItem,
                     IdentityKit, Persona)
from .schemas import (ApprovalDecision, BatchApproval, BatchApprovalConfirmation, BatchWarning, ContentOut, GenerateRequest, KillSwitch,
                     MetricRow, PersonaCreate, PersonaOut)
from .services import approval as approval_svc
from .services import credentials as cred_svc
from .services import inbound as inbound_svc
from .services import publisher as publisher_svc
from .services.content_service import ContentService, PipelineError, _engine
from .services.scheduler import SchedulerService
from .services import activity as activity_svc
from .services import coach as coach_svc
from .worker import worker
from .api.routes import router as api_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
# GUARDRAILS H1: no telemetry. FastAPI 0.165 ships an optional OpenTelemetry middleware;
# make sure the OTel SDK is disabled and never auto-configured, and that no exporter env
# is honoured. See docs/DEPENDENCY_MAP.md §2.
os.environ["OTEL_SDK_DISABLED"] = "true"
os.environ.pop("FASTAPI_OTEL_AUTO_CONFIGURE", None)
log = logging.getLogger("studio")

scheduler = SchedulerService()
content_svc = ContentService()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_personas()
    log_provenance_issues()
    worker.start()
    scheduler.start()
    log.info("studio backend up (dry_run=%s, video=%s)",
             get_settings().dry_run, get_settings().feature_video)
    yield
    scheduler.shutdown()
    worker.shutdown(wait=False)


app = FastAPI(title="Disclosed Multi-Persona AI Studio", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

s = get_settings()
app.mount("/assets", StaticFiles(directory=str(s.assets_dir)), name="assets")

# Mount the management API router (routes.py) with /api prefix
app.include_router(api_router)



# ----------------------------------------------------------------------------- seed
def seed_personas() -> None:
    """Create the three canonical personas + active identity kits if the DB is empty."""
    with Session(_engine()) as session:
        if session.exec(select(Persona)).first():
            return
        from .seed import SEED_PERSONAS

        for spec in SEED_PERSONAS:
            persona = Persona(**{k: v for k, v in spec.items() if k != "kit"})
            session.add(persona)
            session.flush()
            kit = IdentityKit(persona_id=persona.id, **spec["kit"])
            session.add(kit)
            session.flush()
        session.commit()
        log.info("seeded %d personas", len(SEED_PERSONAS))


# ----------------------------------------------------------------------------- meta
def log_provenance_issues() -> None:
    """Startup check (audit-chain finding #4): surface dangling payload paths.

    Dangling rows are audit history and are never deleted here — they are reported so the
    dashboard can show a "file missing" state instead of a broken image.
    """
    from .services.provenance import provenance_report

    with Session(_engine()) as session:
        report = provenance_report(session)
    if report["dangling_count"]:
        log.warning("provenance: %d content item(s) point at a missing payload file: %s",
                    report["dangling_count"],
                    ", ".join(d["payload_path"] for d in report["dangling_payloads"]))
    if report["missing_c2pa_path"]:
        log.warning("provenance: %d image item(s) have no c2pa_path "
                    "(run -m app.services.provenance --backfill)", report["missing_c2pa_path"])


@app.get("/health")
def health():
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


# ----------------------------------------------------------------------------- personas
@app.get("/personas", response_model=list[PersonaOut])
def list_personas():
    with Session(_engine()) as session:
        rows = session.exec(select(Persona)).all()
        return [PersonaOut(id=p.id, slug=p.slug, display_name=p.display_name,
                           account_handle=p.account_handle, status=p.status,
                           disclosure_line=p.disclosure_line, bio=p.bio) for p in rows]


@app.post("/personas", response_model=PersonaOut)
def create_persona(body: PersonaCreate):
    with Session(_engine()) as session:
        if session.exec(select(Persona).where(Persona.slug == body.slug)).first():
            raise HTTPException(409, "persona slug already exists")
        p = Persona(**body.model_dump())
        session.add(p)
        session.commit()
        session.refresh(p)
        return PersonaOut(id=p.id, slug=p.slug, display_name=p.display_name,
                          account_handle=p.account_handle, status=p.status,
                          disclosure_line=p.disclosure_line, bio=p.bio)


@app.post("/kill-switch")
def set_kill_switch(body: KillSwitch):
    """Global and/or per-persona kill switch. Halts generation, scheduling, publishing."""
    with Session(_engine()) as session:
        if body.global_kill is not None:
            # Persist first (GUARDRAILS H5), then sync the in-process cache so all four
            # read sites (content_service/inbound/publisher/scheduler) see it immediately.
            persist_kill_switch(body.global_kill)
            get_settings().global_kill_switch = body.global_kill
            from .audit import append_audit

            append_audit(session, actor="user", action="kill_switch", subject_type="system",
                         subject_id="global", payload={"global_kill": body.global_kill})
        if body.persona_slug:
            p = session.exec(select(Persona).where(Persona.slug == body.persona_slug)).first()
            if not p:
                raise HTTPException(404, "persona not found")
            p.status = "killed" if body.kill else "active"
            from .audit import append_audit

            append_audit(session, actor="user", action="kill_switch", subject_type="persona",
                         subject_id=p.id, payload={"status": p.status})
        session.commit()
    return {"global_kill_switch": read_kill_switch()}


# ----------------------------------------------------------------------------- generate
@app.post("/generate")
def generate(body: GenerateRequest):
    job_id = worker.submit(
        content_svc.generate,
        persona_slug=body.persona_slug, kind=body.kind,
        prompt=body.prompt, batch_size=body.batch_size, actor="user",
    )
    return {"job_id": job_id, "status": "queued"}


@app.get("/jobs/{job_id}")
def job_status(job_id: str):
    """Return the job's current state without blocking.

    The ``Worker`` uses the terminal statuses ``"done"`` and ``"error"`` (see worker.py); the client is
    expected to poll. A server-side wait here would hold a request thread for the whole generation
    and, if written against the wrong status names, spin forever.

    NOTE: This job store is ephemeral (see worker.py). The job state reflects only the current
    process. After a restart, historical jobs will no longer be visible. Use the audit log for
    durable event history.
    """
    job = worker.get(job_id)
    if not job:
        raise HTTPException(404, "unknown job")
    return job


@app.get("/jobs")
def jobs(limit: int = 50):
    """List the last N jobs from the in-memory store.

    NOTE: These jobs are ephemeral and will be lost on restart. See worker.py for details.
    For durable event history, use the audit log.
    """
    return worker.list_jobs(limit)


# ----------------------------------------------------------------------------- content
@app.get("/content")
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


@app.get("/content/{content_id}")
def get_content(content_id: str):
    with Session(_engine()) as session:
        item = session.get(ContentItem, content_id)
        if not item:
            raise HTTPException(404, "not found")
        return _content_out(item)


def _content_out(i: ContentItem) -> dict:
    return {
        "id": i.id, "persona_id": i.persona_id, "kind": i.kind, "status": i.status,
        "caption": i.caption, "consistency_score": i.consistency_score,
        "disclosure": i.disclosure, "payload_path": i.payload_path, "seed": i.seed,
        "model_hash": i.model_hash, "created_at": i.created_at.isoformat(),
        "published_as": i.published_as, "c2pa_path": i.c2pa_path,
    }


# ----------------------------------------------------------------------------- approval
@app.get("/approval-queue")
def approval_queue(persona_slug: str | None = None):
    with Session(_engine()) as session:
        return approval_svc.pending_items(session, persona_slug)


@app.post("/approve")
def approve(body: ApprovalDecision):
    with Session(_engine()) as session:
        try:
            item = approval_svc.decide(session, body.content_item_id, body.decision,
                                       note=body.note, actor="user", batch_id=body.batch_id)
            session.commit()
        except approval_svc.ApprovalError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": item.id, "status": item.status}


@app.post("/batch-approve")
def batch_approve(body: BatchApproval):
    with Session(_engine()) as session:
        result = approval_svc.batch_decide(session, body.content_item_ids, body.decision,
                                           note=body.note, actor="user")
        session.commit()
        return result


@app.post("/batch-approve/confirm")
def confirm_batch_approval(body: BatchApprovalConfirmation):
    """
    Final confirmation endpoint for batch approval/reject.
    This is called after the user reviews the batch preview and confirms.
    """
    with Session(_engine()) as session:
        result = approval_svc.batch_decide(session, body.content_item_ids, body.decision,
                                           note=body.note, actor="user")
        session.commit()
        return result


@app.post("/batch-approve/warn")
def warn_batch_approval(body: BatchWarning):
    """
    Warning endpoint for large batch operations (>10 items).
    Returns a warning with the count and requires a separate confirm call.
    """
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


# ----------------------------------------------------------------------------- publish
@app.post("/publish/{content_id}")
def publish(content_id: str):
    with Session(_engine()) as session:
        try:
            result = publisher_svc.publish(session, content_id, actor="user")
            session.commit()
        except publisher_svc.PublishError as exc:
            raise HTTPException(400, str(exc)) from exc
        return result


# ----------------------------------------------------------------------------- credentials
@app.post("/credentials/{persona_slug}")
def store_credential(persona_slug: str, ig_user_id: str, token: str,
                     dry_run_only: bool = True, scopes: list[str] | None = None):
    with Session(_engine()) as session:
        p = session.exec(select(Persona).where(Persona.slug == persona_slug)).first()
        if not p:
            raise HTTPException(404, "persona not found")
        try:
            cred = cred_svc.store(session, p.id, ig_user_id, token, scopes=scopes,
                                  dry_run_only=dry_run_only)
            session.commit()
        except cred_svc.CredentialError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": cred.id, "dry_run_only": cred.dry_run_only}


@app.post("/credentials/{persona_slug}/live")
def set_live(persona_slug: str, live: bool):
    with Session(_engine()) as session:
        p = session.exec(select(Persona).where(Persona.slug == persona_slug)).first()
        if not p:
            raise HTTPException(404, "persona not found")
        try:
            cred = cred_svc.set_live(session, p.id, live)
            session.commit()
        except cred_svc.CredentialError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": cred.id, "dry_run_only": cred.dry_run_only}


# ----------------------------------------------------------------------------- inbox
@app.get("/inbox")
def inbox(persona_slug: str | None = None):
    with Session(_engine()) as session:
        personas = session.exec(select(Persona)).all()
        out = []
        for p in personas:
            if persona_slug and p.slug != persona_slug:
                continue
            out.append({"persona": p.slug, "items": inbound_svc.fetch_inbox(session, p)})
        return out


@app.post("/inbox/suggest-reply")
def suggest_reply(persona_slug: str, text: str):
    with Session(_engine()) as session:
        p = session.exec(select(Persona).where(Persona.slug == persona_slug)).first()
        if not p:
            raise HTTPException(404, "persona not found")
        item = inbound_svc.suggest_reply(session, p, text)
        session.commit()
        return {"id": item.id, "draft": item.caption, "status": item.status}


# ----------------------------------------------------------------------------- audit
@app.get("/audit")
def audit(limit: int = 200):
    with Session(_engine()) as session:
        rows = session.exec(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
        return [{
            "id": r.id, "ts": r.ts.isoformat(), "actor": r.actor, "action": r.action,
            "subject_type": r.subject_type, "subject_id": r.subject_id,
            "payload_hash": r.payload_hash, "row_hash": r.row_hash, "detail": r.detail,
        } for r in rows]


@app.get("/audit/verify")
def audit_verify():
    with Session(_engine()) as session:
        ok, count, bad = verify_chain(session)
        return {"ok": ok, "rows": count, "first_bad_id": bad}


@app.get("/provenance")
def provenance():
    """Dangling payload paths + image items still missing a c2pa sidecar path."""
    from .services.provenance import provenance_report

    with Session(_engine()) as session:
        return provenance_report(session)


# ----------------------------------------------------------------------------- metrics
@app.get("/metrics")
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


@app.post("/admin/reload")
def reload():
    reload_settings()
    return {"ok": True}
