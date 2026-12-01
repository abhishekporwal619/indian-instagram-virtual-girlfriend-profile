"""FastAPI application — studio backend (docs/ARCHITECTURE.md section 3, section 5).

The app owns lifecycle, static mounts and seeding; all HTTP endpoints live in
``app/api/core.py`` and ``app/api/management.py`` under the single ``/api`` prefix.
"""

from __future__ import annotations

import hmac
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session, select

from .api import (
    audit_router,
    blender_router,
    browser_router,
    core_router,
    library_router,
    management_router,
)
from .config import get_settings
from .db import init_db
from .models import IdentityKit, Persona
from .services.content_service import ContentService
from .services.scheduler import SchedulerService
from .worker import worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
# GUARDRAILS H1: no telemetry. FastAPI 0.165 ships an optional OpenTelemetry middleware;
# make sure the OTel SDK is disabled and never auto-configured, and that no exporter env
# is honoured. See docs/DEPENDENCY_MAP.md section 2.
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
    # Hand the long-lived singletons to the routers via app.state so tests can
    # monkeypatch this module's objects before the app starts.
    app.state.scheduler = scheduler
    app.state.worker = worker
    app.state.content_svc = content_svc
    worker.start()
    scheduler.start()
    log.info("studio backend up (dry_run=%s, video=%s)",
             get_settings().dry_run, get_settings().feature_video)
    yield
    scheduler.shutdown()
    worker.shutdown(wait=False)


app = FastAPI(title="Disclosed Multi-Persona AI Studio", version="1.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def pin_guard(request, call_next):
    """Optional localhost PIN gate (R7): every API call needs X-Studio-PIN when set.

    The status probe and CORS preflight stay open so the UI can render a PIN form;
    nothing else can be read, approved or published without the PIN.
    """
    required = get_settings().pin
    path = request.url.path
    if (not required or request.method == "OPTIONS" or not path.startswith("/api/")
            or path == "/api/auth/status"):
        return await call_next(request)
    if not hmac.compare_digest(request.headers.get("x-studio-pin", ""), required):
        return JSONResponse(status_code=401,
                            content={"detail": "studio PIN required or invalid"},
                            headers={"WWW-Authenticate": "StudioPin"})
    return await call_next(request)


s = get_settings()
app.mount("/assets", StaticFiles(directory=str(s.assets_dir)), name="assets")

# All API routes are mounted under /api by their routers.
app.include_router(core_router)
app.include_router(management_router)
app.include_router(library_router)
app.include_router(audit_router)
app.include_router(blender_router)
app.include_router(browser_router)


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


def _engine():
    from .services.content_service import _engine as engine
    return engine()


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
