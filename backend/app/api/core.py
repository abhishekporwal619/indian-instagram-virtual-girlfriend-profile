"""Core studio API — personas, generation, content, approval, publish, inbox, audit, metrics.

Every route is mounted under ``/api`` (see app.main). Long-lived singletons (worker,
scheduler, content service) live on ``request.app.state`` so tests can monkeypatch the
module-level objects in app.main before the app starts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import desc
from sqlmodel import Session, col, select

from ..audit import append_audit, verify_chain
from ..config import get_settings, reload_settings
from ..db import (
    VALID_AUTOMATION_MODES,
    get_engine,
    persist_automation_mode,
    persist_kill_switch,
    persist_scheduler_armed,
    read_automation_mode,
    read_kill_switch,
)
from ..models import ApprovalQueue, AuditLog, ContentItem, Persona
from ..schemas import (
    ApprovalDecision,
    AutomationModeRequest,
    BatchApproval,
    BatchApprovalConfirmation,
    BatchWarning,
    EditCaptionRequest,
    ExportBundleRequest,
    FeedbackCapture,
    GenerateRequest,
    GuardrailsRequest,
    KillSwitch,
    ManualPublishRequest,
    MetricRow,
    PairingRequest,
    PersonaCreate,
    PersonaOut,
    SchedulerArmRequest,
    VoiceMuxRequest,
    VoicePreviewRequest,
)
from ..services import approval as approval_svc
from ..services import guardrails as guardrails_svc
from ..services import inbound as inbound_svc
from ..services import publisher as publisher_svc
from ..services import reel_mux as reel_mux_svc
from ..services import voice as voice_svc
from ..services.content_service import (
    ContentService,
    _engine,
)
from ..services.scheduler import scheduler_armed

log = logging.getLogger("studio.api")


router = APIRouter(prefix="/api", tags=["core"])

ROOT = Path(__file__).resolve().parents[3]
LOGS_DIR = ROOT / "logs"
BACKUPS_DIR = ROOT / "backups"
def _assets_root() -> Path:
    """The directory stored asset paths are relative to.

    Paths in the DB look like ``assets/personas/...``, so the parent of the configured
    assets dir is the base they resolve against. Reading it from settings (instead of a
    module constant) keeps the hand-off and pairing routes honest under a test or an
    alternate install layout.
    """
    return get_settings().assets_dir.resolve().parent


SAFE_BACKUP_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")
_REDACT_KV = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|passwd|credential|authorization)"
    r"(\s*[:=]\s*[\"']?)([^\s,;\"'}]+)"
)
_REDACT_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
_REDACT_USERINFO = re.compile(r"(?i)(://)[^/@\s:]+:[^/@\s]+@")


def _redact(text: str) -> str:
    """Never render a credential value in the System log viewer (H2/H4)."""
    text = _REDACT_BEARER.sub("Bearer [REDACTED]", text)
    text = _REDACT_KV.sub(r"\1\2[REDACTED]", text)
    return _REDACT_USERINFO.sub(r"\1[REDACTED]@", text)


def _is_staging_detail(detail: dict | None) -> bool:
    """Whether an item's detail marks it as a staging-only Blender render (R10).

    Mirrors ``services.approval.is_staging`` so the Content view's badge agrees with the
    gate that actually blocks approval. Reads provenance as well as the explicit flag,
    because renders written before ``staging_only`` existed carry only the provenance.
    """
    if not isinstance(detail, dict):
        return False
    if detail.get("staging_only"):
        return True
    return detail.get("source") == "blender" or bool(detail.get("raw_render"))


def _rejection_reason(detail: dict) -> str | None:
    """Human-readable reason a rejected item was rejected, or None.

    Every rejection path writes a structured reason into ``ContentItem.detail`` (content
    gate violations, consistency below threshold, near-duplicate). Before this the API
    returned no reason at all, so the Content view could only show the word "rejected" for
    83 of 101 live rows. Keep the wording here, not in the frontend: the same string is
    what an operator cites when they explain a rejection to the person who owns the account.
    """
    if not isinstance(detail, dict) or not detail:
        return None
    gate = detail.get("gate_result") or {}
    violations = detail.get("violations") or gate.get("violations") or []
    if violations:
        names = ", ".join(str(v) for v in violations)
        return f"content gate: {names}"
    reasons = gate.get("reasons") or []
    if reasons:
        return f"content gate: {', '.join(str(r) for r in reasons)}"
    consistency = detail.get("consistency")
    if consistency == "below_threshold":
        score, threshold = detail.get("score"), detail.get("threshold")
        if isinstance(score, (int, float)) and threshold is not None:
            return f"consistency {score:.3f} below threshold {threshold}"
        return "consistency below threshold"
    if consistency == "unscored_no_reference":
        return "not scored — the persona has no canonical reference to score against"
    if detail.get("dedupe") == "near_duplicate":
        return "near-duplicate of an already published item"
    # A Blender render the content gate refused at render time. It carries no rule list:
    # the renderer passed the violations as an audit *payload*, which is stored hashed
    # (audit.py), so they cannot be read back. Say what is known and stop there.
    if detail.get("gate_passed") is False:
        return "content gate: rejected at render time (violated rules were hashed into the audit row)"
    if detail.get("reason"):
        return str(detail["reason"])
    return None


def _content_out(i: ContentItem) -> dict:
    detail = i.detail or {}
    return {
        "id": i.id, "persona_id": i.persona_id, "kind": i.kind, "status": i.status,
        "caption": i.caption, "consistency_score": i.consistency_score,
        "score_breakdown": detail.get("score_breakdown", {}),
        "violations": detail.get("violations", []),
        # The Content view badges staging-only Blender renders, but it was reading
        # `detail`, which this endpoint never returned — so the badge never rendered and
        # a scene render looked like persona media. Export the flag and the reason.
        "staging_only": _is_staging_detail(detail),
        # A reason explains a *rejection*. An item can carry a stale gate result in its
        # detail and then be approved later (the 4 `not scored` rows live this way), so
        # report the reason only while the item is actually rejected — otherwise the
        # Content view paints a red reason on a row that shipped.
        "rejection_reason": _rejection_reason(detail) if i.status == "rejected" else None,
        "disclosure": i.disclosure, "disclosure_label_path": i.disclosure_label_path,
        "payload_path": i.payload_path, "seed": i.seed,
        "model_hash": i.model_hash, "created_at": i.created_at.isoformat(),
        "published_as": i.published_as, "c2pa_path": i.c2pa_path,
        "edited_from_id": i.edited_from_id, "edit_count": i.edit_count,
    }

# --------------------------------------------------------------------------- meta
# --------------------------------------------------------------------------- local PIN (R7)
@router.get("/auth/status")
def auth_status():
    """Unauthenticated probe: tells the UI whether a local PIN is configured."""
    return {"required": bool(get_settings().pin)}


@router.get("/health")
def health(request: Request):
    scheduler = request.app.state.scheduler
    return {
        "status": "ok",
        "dry_run": get_settings().dry_run,
        "global_kill_switch": read_kill_switch(),
        "guardrails": guardrails_svc.state(),
        "automation_mode": read_automation_mode(),
        "feature_video": get_settings().feature_video,
        "consistency_threshold": get_settings().consistency_threshold,
        "llm_model": get_settings().llm_model,
        "llm_base_url": get_settings().llm_base_url,
        "comfy_base_url": get_settings().comfy_base_url,
        "scheduler": scheduler.status(),
        "worker": request.app.state.worker.status(),
    }


@router.get("/system/mode")
def get_automation_mode():
    """Return the operator-selected mode (manual or assisted).

    Assisted means scheduled *draft generation* only. Publishing always needs a
    separate explicit approval; there is no unattended-publish mode (GUARDRAILS H4).
    """
    return {
        "mode": read_automation_mode(),
        "options": list(VALID_AUTOMATION_MODES),
        "scheduled_drafts_enabled": read_automation_mode() == "assisted",
        "approval_required": True,
        "unattended_publish": False,
    }


@router.post("/system/mode")
def set_automation_mode(body: AutomationModeRequest):
    mode = body.mode.strip().lower()
    if mode not in VALID_AUTOMATION_MODES:
        raise HTTPException(status_code=400, detail=f"invalid automation mode: {body.mode!r}")
    previous = read_automation_mode()
    persist_automation_mode(mode)
    with Session(_engine()) as session:
        append_audit(
            session,
            actor="user",
            action="automation_mode_changed",
            subject_type="system",
            subject_id="automation_mode",
            detail={"from": previous, "to": mode},
        )
        session.commit()
    return {"ok": True, "mode": mode, "previous": previous}


@router.get("/guardrails")
def get_guardrails():
    """Return the single internal-guardrail toggle and its exact scope."""
    return guardrails_svc.state()


@router.post("/guardrails")
def set_guardrails(body: GuardrailsRequest):
    """Owner override for *internal* checks only (docs/GUARDRAILS.md section 4a).

    Publishing is still an explicit action through the official Graph API.
    This endpoint never enables auto-approve or unattended publishing.
    """
    previous = guardrails_svc.enabled()
    state = guardrails_svc.set_enabled(body.enabled)
    with Session(_engine()) as session:
        append_audit(
            session,
            actor="user",
            action="guardrails_override",
            subject_type="system",
            subject_id="guardrails",
            detail={"from": previous, "to": body.enabled,
                    "bypassed": state["bypassed"], "always_on": state["always_on"]},
        )
        session.commit()
    return state


@router.post("/admin/reload")
def reload(request: Request):
    """Apply `backend/.env` changes without a restart.

    Reloading the settings cache is not enough on its own: the scheduler registers its
    jobs at startup, so a changed arming switch (or cadence) would silently keep the
    old state. Re-sync the jobs here and return the live scheduler state so the caller
    can see what actually took effect.
    """
    reload_settings()
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None:
        with Session(_engine()) as session:
            scheduler.sync_jobs(session)
    return {"ok": True, "scheduler": scheduler.status() if scheduler is not None else None}


@router.get("/system/scheduler")
def scheduler_state(request: Request):
    """Arming switch + live APScheduler state for the draft scheduler (decision C7)."""
    scheduler = getattr(request.app.state, "scheduler", None)
    status = scheduler.status() if scheduler is not None else {
        "running": False, "armed_jobs": 0, "registered_jobs": 0, "will_fire": False, "jobs": [],
    }
    return {
        "switch_armed": scheduler_armed(),
        "automation_mode": read_automation_mode(),
        "global_kill_switch": read_kill_switch(),
        **status,
    }


@router.post("/system/scheduler")
def set_scheduler_arm(body: SchedulerArmRequest, request: Request):
    """Arm or disarm the draft scheduler — an explicit operator action (C7).

    Arming only registers DRAFT generation on each persona's cadence. Nothing is
    published, replied to, or commented: approval stays manual and there is no
    unattended-publish mode (H4). ``confirm`` must be true so this cannot be triggered
    from an accidental click or a stray script.
    """
    if not body.confirm:
        raise HTTPException(
            422,
            "confirm=true is required: arming makes the app generate drafts on a timer",
        )
    if body.armed and read_kill_switch():
        raise HTTPException(
            409, "global kill switch is ON — clear it before arming the scheduler"
        )
    previous = scheduler_armed()
    persist_scheduler_armed(body.armed)
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None:
        with Session(_engine()) as session:
            scheduler.sync_jobs(session)
    with Session(_engine()) as session:
        append_audit(
            session,
            actor="user",
            action="scheduler_arm_change",
            subject_type="system",
            subject_id="scheduler",
            detail={"from": previous, "to": bool(body.armed)},
        )
        session.commit()
    return scheduler_state(request)


# --------------------------------------------------------------------------- system (M-L)
def _public_url(url: str) -> str:
    """Strip userinfo/query/fragment so a configured secret is never rendered."""
    try:
        p = urlparse(url)
    except Exception:
        return "[REDACTED]"
    if not p.scheme or not p.hostname:
        return "[REDACTED]"
    port = p.port or (443 if p.scheme == "https" else 80)
    base = f"{p.scheme}://{p.hostname}:{port}{p.path or '/'}"
    return base


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # never follow a loopback probe off-box


def _loopback_origin(url: str) -> str | None:
    """Return `scheme://host:port` only for loopback URLs; never probe the internet."""
    try:
        p = urlparse(url)
    except Exception:
        return None
    if p.scheme not in ("http", "https"):
        return None
    if (p.hostname or "").lower() not in {"127.0.0.1", "localhost", "::1"}:
        return None
    port = p.port or (443 if p.scheme == "https" else 80)
    return f"{p.scheme}://{p.hostname}:{port}"


_AUTH_CODES = {401, 403}


def _probe_detail(origin: str, path: str = "/") -> dict:
    """Probe one loopback service and classify it.

    ``ok``       — listener answered a route that exists (2xx/3xx, or a 401/403
                   auth wall: the route is there, we just did not present a key).
    ``degraded`` — listener is up but the route/protocol does not match (404/405/
                   415/other 4xx). The service is reachable, its contract is not.
    ``down``     — refused/timed out, or 5xx.
    """
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(origin + path, timeout=2) as r:
            code: int | None = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception:
        return {"status": "down", "code": None, "path": path}
    if code is None:
        return {"status": "down", "code": None, "path": path}
    if code < 400 or code in _AUTH_CODES:
        status = "ok"
    elif code >= 500:
        status = "down"
    else:
        status = "degraded"
    return {"status": status, "code": code, "path": path}


def _probe(origin: str, path: str = "/") -> str:
    """Back-compat shim: HTTP code as a string, or ``down``."""
    detail = _probe_detail(origin, path)
    return str(detail["code"]) if detail["code"] is not None else "down"


def _checkpoint_db() -> None:
    """Fold the SQLite WAL into the main file before hashing/copying it."""
    with get_engine().connect() as conn:
        conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")


def _replace_path(src: Path, dst: Path) -> None:
    """Rename over a locked destination with short backoff.

    On Windows the process may briefly hold a SQLite/AV handle on ``dst``; the
    old code failed at the first ``os.replace`` with WinError 5 and declared the
    whole restore broken. Retry only Windows sharing violations, never POSIX or
    genuine permission failures.
    """
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 7:
                raise
            time.sleep(0.15 * (attempt + 1))


def _remove_path(path: Path) -> None:
    """Remove a SQLite sidecar, tolerating a brief Windows sharing lock."""
    for attempt in range(8):
        try:
            path.unlink(missing_ok=True)
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 7:
                raise
            time.sleep(0.15 * (attempt + 1))


def _db_stats() -> dict:
    with Session(get_engine()) as s:
        max_audit = s.exec(select(AuditLog.id).order_by(desc(col(AuditLog.id)))).first()
        content_rows = len(s.exec(select(ContentItem.id)).all())
    return {"max_audit_id": int(max_audit or 0), "content_rows": content_rows}


def _content_hashes(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not root.is_dir():
        return out
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _safe_backup_name(name: str) -> str:
    if not SAFE_BACKUP_NAME.fullmatch(name) or ".." in name or name in {".", ".."}:
        raise HTTPException(400, "invalid backup name")
    return name


def _backup_dir(name: str) -> Path:
    path = (BACKUPS_DIR / _safe_backup_name(name)).resolve()
    if path.parent != BACKUPS_DIR.resolve():
        raise HTTPException(400, "backup must live under backups/")
    if not path.is_dir():
        raise HTTPException(404, f"backup {name} not found")
    return path


def _gpu_info() -> dict:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=3,
        ).stdout.strip().splitlines()
        if out:
            parts = [p.strip() for p in out[0].split(",")]
            return {
                "name": parts[0],
                "total_mib": int(re.sub(r"[^0-9]", "", parts[1]) or 0),
                "free_mib": int(re.sub(r"[^0-9]", "", parts[2]) or 0),
            }
    except Exception:
        pass
    return {"name": None, "total_mib": None, "free_mib": None, "note": "nvidia-smi unavailable"}


@router.get("/system/health")
def system_health(request: Request):
    """Read-only service/disk/GPU probes. All model endpoints are loopback-only."""
    s = get_settings()
    llm_origin = _loopback_origin(s.llm_base_url)
    comfy_origin = _loopback_origin(s.comfy_base_url)
    backend_origin = "http://127.0.0.1:8000"
    llm_probe = (_probe_detail(llm_origin, "/v1/models") if llm_origin
                 else {"status": "down", "code": None, "path": "/v1/models", "error": "unsafe-config"})
    comfy_probe = (_probe_detail(comfy_origin, "/system_stats") if comfy_origin
                   else {"status": "down", "code": None, "path": "/system_stats", "error": "unsafe-config"})
    services = {
        "llm": {"endpoint": _public_url(s.llm_base_url), **llm_probe},
        "comfy": {"endpoint": _public_url(s.comfy_base_url), **comfy_probe},
        "backend": {"endpoint": backend_origin, **_probe_detail(backend_origin, "/api/health")},
    }
    db_ok = True
    try:
        with Session(get_engine()) as session:
            session.connection().exec_driver_sql("SELECT 1")
    except Exception:
        db_ok = False
    usage = shutil.disk_usage(str(ROOT))
    services["backend"]["db"] = "ok" if db_ok else "error"
    # ``healthy`` keeps its historical meaning (nothing is down) so existing
    # callers keep working; ``all_ok`` is the strict verdict a diagnostics panel
    # should show when a service is up but answering the wrong contract.
    healthy = db_ok and all(v["status"] != "down" for v in services.values())
    all_ok = healthy and all(v["status"] == "ok" for v in services.values())
    return {
        "healthy": healthy,
        "all_ok": all_ok,
        "degraded": [name for name, v in services.items() if v["status"] == "degraded"],
        "services": services,
        "db": {"ok": db_ok, "database": Path(s.db_path).name},
        "disk": {"total_gb": round(usage.total / 2**30, 1), "free_gb": round(usage.free / 2**30, 1)},
        "gpu": _gpu_info(),
        "ffmpeg": {"available": shutil.which("ffmpeg") is not None},
        "scheduler": {
            **request.app.state.scheduler.status(),
            "switch_armed": scheduler_armed(),
        },
        "worker": request.app.state.worker.status(),
        "global_kill_switch": read_kill_switch(),
    }


@router.get("/system/logs")
def system_logs(service: str | None = None, lines: int = 100):
    """Tail logs/*.log with credential values redacted. Read-only."""
    if service is not None and not re.fullmatch(r"[A-Za-z0-9_-]+", service or ""):
        raise HTTPException(400, "invalid service name")
    lines = max(1, min(int(lines), 500))
    if not LOGS_DIR.is_dir():
        return {"files": []}
    files = sorted(
        (p for p in LOGS_DIR.glob("*.log") if service is None or p.stem == service),
        key=lambda p: p.name,
    )
    out = []
    for p in files:
        tail = p.read_text(errors="replace").splitlines()[-lines:]
        out.append({"service": p.stem, "lines": [_redact(line) for line in tail]})
    return {"files": out}


@router.get("/system/settings")
def system_settings(request: Request):
    """Read-only settings view. Credentials and secret values are never included."""
    s = get_settings()
    return {
        "llm_base_url": _public_url(s.llm_base_url),
        "llm_model": s.llm_model,
        "comfy_base_url": _public_url(s.comfy_base_url),
        "dry_run": s.dry_run,
        "feature_video": s.feature_video,
        "global_kill_switch": read_kill_switch(),
        "consistency_threshold": s.consistency_threshold,
        "max_retries": s.max_retries,
        "allow_hash_embedder": s.allow_hash_embedder,
        "timeouts_s": {"llm": s.llm_timeout_s, "comfy": s.comfy_timeout_s},
        "storage": {
            "database": Path(s.db_path).name,
            "content_dir": Path(s.content_dir).name,
            "assets_dir": Path(s.assets_dir).name,
        },
        "scheduler": request.app.state.scheduler.status(),
        "edit_note": "Settings are read-only here; edit .env then POST /api/admin/reload.",
    }


@router.get("/system/backups")
def system_backups():
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for p in sorted(BACKUPS_DIR.iterdir()):
        if not p.is_dir() or not SAFE_BACKUP_NAME.fullmatch(p.name):
            continue
        meta_file = p / "meta.json"
        if not meta_file.is_file():
            continue
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append({
            "name": p.name,
            "created_at": meta.get("created_at"),
            "reason": meta.get("reason", ""),
            "db_sha256": meta.get("db_sha256", ""),
            "bytes": sum(f.stat().st_size for f in p.rglob("*") if f.is_file()),
        })
    return {"backups": out}


@router.post("/system/backup")
def system_backup(body: dict | None = None):
    """Copy the DB + content tree into backups/<timestamp>/ and record it in the audit chain."""
    reason = str((body or {}).get("reason") or "")[:200]
    s = get_settings()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    name = f"backup-{stamp}-{os.urandom(3).hex()}"
    if not SAFE_BACKUP_NAME.fullmatch(name):
        raise HTTPException(400, "invalid generated backup name")
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    dst = BACKUPS_DIR / name
    with Session(get_engine()) as session:
        append_audit(session, actor="user", action="system_backup", subject_type="system",
                     subject_id=name, detail={"reason": reason})
        session.commit()
    _checkpoint_db()
    staging = BACKUPS_DIR / f".{name}.tmp"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        shutil.copy2(s.db_path, staging / "studio.db")
        content_root = Path(s.content_dir)
        if content_root.is_dir():
            shutil.copytree(content_root, staging / "content", symlinks=True)
        manifest = _content_hashes(content_root)
        (staging / "content_manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
        )
        db_sha = hashlib.sha256((staging / "studio.db").read_bytes()).hexdigest()
        meta = {
            "name": name,
            "created_at": datetime.now(UTC).isoformat(),
            "reason": reason,
            "db_sha256": db_sha,
            "stats": _db_stats(),
            "content_files": len(manifest),
            # Say it in the artifact, not only in the docs: encrypted IG tokens live in
            # data/.token_key, which is deliberately excluded. Restoring this backup on
            # another machine therefore cannot decrypt them and every publish/verify call
            # fails with no obvious cause. (H2: the key is a secret, never a backup payload.)
            "token_key_included": False,
            "token_key_path": str(getattr(s, "token_key_path", "data/.token_key")),
            "token_key_note": (
                "data/.token_key is NOT in this backup. Copy it separately when moving a "
                "backup to another machine, or stored account credentials cannot be decrypted."
            ),
        }
        (staging / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        os.replace(staging, dst)
    except Exception as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise HTTPException(500, f"backup failed: {type(exc).__name__}: {exc}")
    return {"ok": True, **meta}


@router.post("/system/restore")
def system_restore(body: dict):
    """Restore only from a validated backup dir. Never silently overwrite newer data."""
    if body.get("confirm") is not True:
        raise HTTPException(400, "restore requires confirm=true (explicit user action)")
    name = str(body.get("name") or "")
    force = body.get("force") is True
    src = _backup_dir(name)
    meta_file = src / "meta.json"
    db_file = src / "studio.db"
    if not meta_file.is_file() or not db_file.is_file():
        raise HTTPException(400, "backup is incomplete (meta.json / studio.db missing)")
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        manifest = json.loads((src / "content_manifest.json").read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(400, f"backup metadata unreadable: {type(exc).__name__}")

    db_sha = hashlib.sha256(db_file.read_bytes()).hexdigest()
    if db_sha != meta.get("db_sha256"):
        raise HTTPException(409, "backup DB failed its sha256 check; refusing restore")

    # Verify every backed-up content file before touching live state.
    content_src = src / "content"
    for rel, expected in manifest.items():
        rel_path = Path(rel)
        if rel_path.is_absolute() or ".." in rel_path.parts:
            raise HTTPException(400, f"unsafe entry in backup manifest: {rel}")
        candidate = content_src / rel_path
        if not candidate.is_file() or hashlib.sha256(candidate.read_bytes()).hexdigest() != expected:
            raise HTTPException(409, f"backup content failed its sha256 check: {rel}")

    s = get_settings()
    live = _db_stats()
    backup_stats = meta.get("stats") or {}
    live_content = _content_hashes(Path(s.content_dir))
    reasons = []
    if int(live["max_audit_id"]) > int(backup_stats.get("max_audit_id", 0)):
        reasons.append(f"audit row {live['max_audit_id']} is newer than backup row {backup_stats.get('max_audit_id', 0)}")
    if int(live["content_rows"]) > int(backup_stats.get("content_rows", 0)):
        reasons.append(f"live DB has {live['content_rows']} content rows vs backup {backup_stats.get('content_rows', 0)}")
    if live_content != manifest:
        reasons.append("content files changed since the backup")
    if reasons and not force:
        raise HTTPException(409, "refusing restore: " + "; ".join(reasons) + ". Use force=true only after reviewing the newer data.")

    # Stage content beside the live tree (same volume), then swap atomically.
    content_root = Path(s.content_dir)
    nonce = os.urandom(4).hex()
    staging_content = content_root.parent / f".{content_root.name}.restore-{nonce}"
    old_content = content_root.parent / f".{content_root.name}.restore-old-{nonce}"
    staging_db = Path(s.db_path).with_name(Path(s.db_path).name + f".restore-{nonce}")
    try:
        if content_src.is_dir():
            shutil.copytree(content_src, staging_content, symlinks=True)
        else:
            staging_content.mkdir(parents=True)
        for rel, expected in manifest.items():
            candidate = staging_content / rel
            if hashlib.sha256(candidate.read_bytes()).hexdigest() != expected:
                raise HTTPException(409, f"staged content hash mismatch: {rel}")
        shutil.copy2(db_file, staging_db)
        if hashlib.sha256(staging_db.read_bytes()).hexdigest() != db_sha:
            raise HTTPException(409, "staged DB hash mismatch")
        _checkpoint_db()
        # Close WAL sidecars before swapping the main file: a stale -wal from the
        # old DB would otherwise be replayed onto the restored file. DELETE mode
        # drops the sidecars; the next connection re-enables WAL via pragmas.
        with get_engine().connect() as conn:
            conn.exec_driver_sql("PRAGMA journal_mode=DELETE")
        get_engine().dispose()
        db_path = Path(s.db_path)
        _remove_path(Path(str(db_path) + "-wal"))
        _remove_path(Path(str(db_path) + "-shm"))
        _replace_path(staging_db, db_path)
        get_engine().dispose()  # next connection reads the restored file
        if content_root.exists():
            _replace_path(content_root, old_content)
        try:
            _replace_path(staging_content, content_root)
        except Exception:
            if old_content.exists():
                _replace_path(old_content, content_root)
            raise
        if old_content.exists():
            shutil.rmtree(old_content, ignore_errors=True)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"restore failed: {type(exc).__name__}: {exc}")

    reload_settings()
    # Prove the restored artifact is a usable DB, not just a byte-identical file.
    with sqlite3.connect(Path(s.db_path)) as raw:
        integrity = raw.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        raise HTTPException(500, f"restored DB failed integrity_check: {integrity}")
    with Session(get_engine()) as check:
        chain_ok, chain_len, chain_problem = verify_chain(check)
    if not chain_ok:
        raise HTTPException(500, f"restored audit chain invalid: {chain_problem}")
    # A restore replaces the DB verbatim (so its sha256 round-trips). Record the
    # operation beside the backups instead of appending to the restored chain.
    with (BACKUPS_DIR / "restore-log.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "ts": datetime.now(UTC).isoformat(),
            "name": name, "force": force, "db_sha256": db_sha,
        }) + "\n")
    return {"ok": True, "name": name, "db_sha256": db_sha, "force": force}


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
            detail="video module is disabled (FEATURE_VIDEO off; docs/LOCAL_STACK.md section 5)",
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


# ------------------------------------------------------------------- manual hand-off

@router.get("/publish/pairing-plan")
def publish_pairing_plan():
    """Read-only: which approved caption drafts have a render waiting for them.

    A caption with no media cannot be posted, so the plan and the applied run use the
    same function — the dry run is exactly what the button will do.
    """
    from ..services import pairing

    with Session(_engine()) as session:
        return pairing.plan(session, root=_assets_root())


@router.post("/publish/pairing")
def publish_pairing(body: PairingRequest | None = None):
    """Attach approved captions to uncaptioned renders.

    The image keeps its own status, so the composed item still needs a human approval
    row before it can be published — pairing composes, it never publishes.
    """
    from ..services import pairing

    ids = body.caption_ids if body else None
    with Session(_engine()) as session:
        applied = pairing.apply(session, root=_assets_root(), caption_ids=ids)
        session.commit()
        return {"applied": applied, "count": len(applied)}


@router.get("/publish/pairing/{image_id}")
def publish_paired_detail(image_id: str):
    """Show the approved caption paired into an image, for a reversible UI preview."""
    from ..services import pairing

    with Session(_engine()) as session:
        detail = pairing.paired_detail(session, image_id)
    if not detail:
        raise HTTPException(404, "image not found or not paired")
    return detail


@router.post("/publish/pairing/{image_id}/unpair")
def publish_unpair(image_id: str):
    """Undo one pairing. Statuses and caption text are preserved; only links are cleared."""
    from ..services import pairing

    with Session(_engine()) as session:
        result = pairing.unpair(session, image_id)
        if result["unpaired"]:
            session.commit()
    return result


@router.get("/publish/ready")
def publish_ready():
    """Approved items a human can post now, plus which lanes are open.

    The UI needs the lane status in one place: manual is live today, the Graph API lane
    is dry-run until tokens + a public image URL exist, and browser automation of
    instagram.com is deliberately not implemented.
    """
    from ..services import handoff

    s = get_settings()
    with Session(_engine()) as session:
        items = handoff.ready(session, root=_assets_root())
    return {
        "items": items,
        "lanes": {
            "manual": {"state": "active",
                       "detail": "You post in your own browser; the studio prepares the "
                                 "packet and records the permalink."},
            "graph_api": {"state": "dry_run" if s.dry_run else "live",
                          "detail": ("Builds the official Graph API payload and sends nothing."
                                     if s.dry_run else
                                     "Official Graph API with per-account tokens.")},
            "browser_automation": {"state": "not_implemented",
                                   "detail": "Driving instagram.com for you violates "
                                             "Instagram's terms and risks the accounts; "
                                             "blocked by publishing policy."},
        },
        "dry_run": bool(s.dry_run),
    }


@router.get("/publish/packet/{content_id}")
def publish_packet(content_id: str):
    """Everything a human needs to post one approved item. Read-only."""
    from ..services import handoff

    with Session(_engine()) as session:
        try:
            return handoff.packet(session, content_id, root=_assets_root())
        except handoff.HandoffError as exc:
            raise HTTPException(422, str(exc)) from exc


@router.post("/publish/manual")
def publish_manual(body: ManualPublishRequest):
    """Record a post the operator made by hand. The only non-Graph route to 'published'."""
    from ..services import handoff

    with Session(_engine()) as session:
        try:
            result = handoff.record_manual(session, body.content_item_id, url=body.url,
                                           note=body.note, actor="user")
            session.commit()
        except handoff.HandoffError as exc:
            raise HTTPException(422, str(exc)) from exc
        return result


# --------------------------------------------------------------------------- feedback (C1)
@router.post("/feedback")
def record_feedback(body: FeedbackCapture):
    """Attach one human-read performance reading to a published post.

    Advisory only: this never changes the item's status, never touches the approval queue
    and never publishes or schedules anything. Refused for anything not already published.
    """
    from ..services import feedback

    with Session(_engine()) as session:
        try:
            row = feedback.record(session, body.content_item_id, likes=body.likes,
                                  saves=body.saves, comments=body.comments,
                                  reach=body.reach, note=body.note, actor="user")
            session.commit()
        except feedback.FeedbackError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {
            "id": row.id,
            "content_item_id": row.content_item_id,
            "permalink": row.permalink,
            "captured_at": row.captured_at.isoformat(),
        }


@router.get("/content/{content_id}/preview")
def content_preview(content_id: str):
    """One item rendered as an Instagram post card (read-only).

    Feeds the replica view the operator approves from: persona handle/avatar, media,
    disclosure-applied caption, and any readings already recorded off the live post.
    """
    from ..services import post_preview

    with Session(_engine()) as session:
        try:
            return post_preview.preview(session, content_id, root=_assets_root())
        except post_preview.PreviewError as exc:
            raise HTTPException(404, str(exc)) from exc


@router.get("/feedback/{persona_slug}/posts")
def feedback_posts(persona_slug: str, limit: int = 30):
    """Published posts for one persona with their recorded readings — read-only.

    Existing, unread posts are listed explicitly so the feedback loop asks for a
    reading instead of quietly learning nothing.
    """
    from ..services import post_preview

    with Session(_engine()) as session:
        try:
            return post_preview.board(session, persona_slug,
                                      root=_assets_root(), limit=limit)
        except post_preview.PreviewError as exc:
            raise HTTPException(404, str(exc)) from exc


@router.get("/feedback/{persona_slug}")
def read_feedback(persona_slug: str):
    """What the studio has learned from this persona's real posts. Read-only."""
    from ..services import feedback

    with Session(_engine()) as session:
        persona = session.exec(select(Persona).where(Persona.slug == persona_slug)).first()
        if persona is None:
            raise HTTPException(404, f"unknown persona {persona_slug!r}")
        summary = feedback.summarise(session, persona.id)
        summary["learnings"] = feedback.learning_block(session, persona.id)
        return summary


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


# --------------------------------------------------------------------------- manual export bundle (C3/R5)
@router.post("/export/bundle")
def export_bundle(body: ExportBundleRequest):
    """ZIP approved items for manual posting. No upload, no publish, no automation.

    Fail closed: an item without an asset, disclosure or C2PA sidecar is skipped and
    reported, never bundled as if complete. Only ``approved`` items are eligible.
    """
    from ..services.export_bundle import ExportError, build_bundle

    with Session(_engine()) as session:
        try:
            result = build_bundle(session, body.ids, root=ROOT)
        except ExportError as exc:
            raise HTTPException(422, str(exc)) from exc
        append_audit(session, actor="user", action="export_bundle",
                     subject_type="contentitem", subject_id=",".join(result["items"]),
                     payload={"sha256": result["sha256"], "items": result["items"],
                              "skipped": result["skipped"]})
        session.commit()
    name = Path(result["zip"]).name
    return FileResponse(
        result["zip"], media_type="application/zip", filename=name,
        headers={"X-Export-Items": str(len(result["items"])),
                 "X-Export-Skipped": str(len(result["skipped"])),
                 "X-Export-SHA256": result["sha256"]},
    )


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
# Audit explorer routes (list / export / verify) live in api/audit.py. Kept here as a
# pointer so the metrics count below stays close to its original context.


@router.get("/provenance")
def provenance():
    """Dangling payload paths + image items still missing a c2pa sidecar path."""
    from ..services.provenance import provenance_report

    with Session(_engine()) as session:
        return provenance_report(session)


# --------------------------------------------------------------------------- metrics
@router.get("/metrics")
def metrics():
    """Content quality / consistency / approval throughput ONLY (H6 — no addiction proxies).

    Every row is either measured or explicitly `null` — a real 0.0 is never padded over an
    unmeasurable quantity. `note` carries context that cannot be a float (a timestamp, a
    category) without inventing a number for it.
    """
    with Session(_engine()) as session:
        items = session.exec(select(ContentItem)).all()
        queued = session.exec(select(ApprovalQueue)).all()
        scores = [i.consistency_score for i in items if i.consistency_score is not None]
        audit_rows = session.exec(select(AuditLog)).all()

        # Safety-gate blocks, counted from the audit trail rather than inferred from the
        # absence of a rejection (H5: every render writes a `safety` row with detail.verdict).
        safety_by_category: dict[str, int] = {}
        gate_rejections = 0
        for row in audit_rows:
            detail = row.detail or {}
            if row.action == "safety":
                verdict = str(detail.get("verdict") or "unknown")
                safety_by_category[verdict] = safety_by_category.get(verdict, 0) + 1
            elif row.action == "gate_rejected":
                gate_rejections += 1

        # Restore-proof: the last verified restore, read from the operator-visible restore log.
        restore_proofs = 0
        restore_last: str | None = None
        restore_age_days: float | None = None
        log_path = BACKUPS_DIR / "restore-log.jsonl"
        if log_path.exists():
            for line in log_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                restore_proofs += 1
                ts = entry.get("ts")
                if ts and (restore_last is None or ts > restore_last):
                    restore_last = ts
        if restore_last:
            try:
                then = datetime.fromisoformat(restore_last)
                restore_age_days = round(
                    (datetime.now(UTC) - then).total_seconds() / 86400.0, 2
                )
            except ValueError:
                restore_age_days = None

        rows = [
            MetricRow(metric="content_total", value=float(len(items))).model_dump(),
            MetricRow(metric="content_published", value=float(
                sum(1 for i in items if i.status == "published"))).model_dump(),
            MetricRow(metric="content_published_manual", value=float(
                sum(1 for i in items if (i.published_as or "").startswith("manual:")))).model_dump(),
            MetricRow(metric="content_rejected", value=float(
                sum(1 for i in items if i.status == "rejected"))).model_dump(),
            MetricRow(metric="consistency_samples", value=float(len(scores))).model_dump(),
            MetricRow(metric="consistency_mean",
                      value=float(sum(scores) / len(scores)) if scores else None).model_dump(),
            MetricRow(metric="consistency_min", value=float(min(scores)) if scores else None).model_dump(),
            MetricRow(metric="approval_throughput",
                      value=float(sum(1 for q in queued if q.status in {"approved", "rejected"}))).model_dump(),
            MetricRow(metric="approval_pending",
                      value=float(sum(1 for q in queued if q.status == "pending"))).model_dump(),
            MetricRow(metric="audit_rows", value=float(len(audit_rows))).model_dump(),
            MetricRow(metric="gate_rejections", value=float(gate_rejections),
                      note="content-policy rejections recorded in the audit chain").model_dump(),
            MetricRow(metric="restore_proofs", value=float(restore_proofs),
                      note=restore_last or "no verified restore recorded").model_dump(),
            MetricRow(metric="restore_proof_age_days", value=restore_age_days,
                      note=restore_last or "no verified restore recorded").model_dump(),
        ]
        for category in sorted(safety_by_category):
            rows.append(MetricRow(
                metric=f"safety_blocks.{category}",
                value=float(safety_by_category[category]),
                note="rows written by the mandatory safety check",
            ).model_dump())
        return rows


# =============================================================================
# Schedule Cadence API (Phase 4)
# =============================================================================

from datetime import timedelta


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
    now = now or datetime.now(UTC)
    hour, minute = (int(part) for part in hhmm.split(":"))
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    while candidate.toordinal() % days != 0:
        candidate += timedelta(days=1)
    return candidate.isoformat()


def _schedule_out(persona, scheduler=None) -> dict:
    """Cadence preview.

    ``next_run`` is the *real* next fire time read from APScheduler, or ``None``.
    ``projected_slot`` is the locally computed slot the cadence would produce if the
    job were live — clearly labelled as a projection, because it is not a
    commitment the scheduler has made (jobs are currently registered paused).
    """
    from ..config import get_settings
    from ..db import read_automation_mode

    enabled, days, hhmm = _cadence(persona)
    state = scheduler.job_state(persona.slug) if scheduler is not None else {
        "exists": False, "paused": False, "next_run": None}

    blocked_by: list[str] = []
    if not enabled:
        blocked_by.append("cadence_disabled")
    else:
        if not state["exists"]:
            blocked_by.append("no_scheduler_job")
        elif state["paused"]:
            # Two distinct causes: the arming switch is off (the shipped default) vs. a
            # job that was armed and then paused. The switch is the persisted operator
            # choice, not the raw env default, or the UI would claim disarmed while armed.
            if not scheduler_armed():
                blocked_by.append("scheduler_disarmed")
            blocked_by.append("job_registered_paused")
        if read_automation_mode() == "manual":
            blocked_by.append("automation_mode_manual")
        if get_settings().global_kill_switch:
            blocked_by.append("global_kill_switch")

    next_run = state["next_run"] if enabled and not state["paused"] else None
    return {
        "slug": persona.slug,
        "display_name": persona.display_name,
        "enabled": enabled,
        "every_days": days,
        "time": hhmm,
        "next_run": next_run,
        "projected_slot": _next_run(days, hhmm) if enabled else None,
        "will_run_automatically": bool(next_run) and not blocked_by,
        "blocked_by": blocked_by,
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
def get_schedules(request: Request):
    """Cadence + real scheduler state for active personas."""
    scheduler = getattr(request.app.state, "scheduler", None)
    with Session(_engine()) as session:
        personas = session.exec(
            select(Persona).where(Persona.status == "active")
        ).all()
        return [_schedule_out(p, scheduler) for p in personas]


@router.get("/schedules/{slug}")
def get_schedule(slug: str, request: Request):
    scheduler = getattr(request.app.state, "scheduler", None)
    with Session(_engine()) as session:
        persona = _active_persona(session, slug)
        if not persona or persona.status != "active":
            raise HTTPException(404, f"Persona {slug} not found or not active")
        return _schedule_out(persona, scheduler)


@router.patch("/schedules/{slug}")
def update_schedule(slug: str, body: dict, request: Request):
    scheduler = getattr(request.app.state, "scheduler", None)
    changes = _validated_cadence_changes(body)
    with Session(_engine()) as session:
        persona = _active_persona(session, slug)
        if not persona or persona.status != "active":
            raise HTTPException(404, f"Persona {slug} not found or not active")
        persona.cadence = {**(persona.cadence or {}), **changes}
        session.add(persona)
        session.commit()
        session.refresh(persona)
        persona = session.exec(select(Persona).where(Persona.slug == slug)).first()
        # Apply the change to the live scheduler now: PATCH used to be invisible until the
        # process restarted, so toggling `enabled` off did not stop an armed job.
        if scheduler is not None:
            try:
                scheduler.sync_jobs(session)
            except Exception as exc:  # scheduler hiccup must not lose the saved cadence
                log.warning("scheduler sync after cadence PATCH failed: %s", exc)
        return _schedule_out(persona, scheduler)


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


# --------------------------------------------------------------------- voice (Phase 3)
# Local Piper TTS. CPU-only, offline: piper.exe reads a local .onnx voice and writes a
# WAV under assets/audio/, which main.py already serves at /assets. Nothing is uploaded,
# nothing is approved, nothing publishes — a preview is a file on this machine.
@router.get("/voice/status")
def voice_status():
    """Whether the local voice can render, and exactly what is missing if not."""
    st = voice_svc.status()
    st["max_chars"] = get_settings().tts_max_chars
    st["timeout_s"] = get_settings().tts_timeout_s
    st["mux"] = {"available": reel_mux_svc.ffmpeg_path() is not None}
    return st


@router.get("/voice/clips")
def voice_clips():
    """Voiceovers already rendered on this machine (newest first, bounded)."""
    audio_dir = Path(get_settings().assets_dir) / "audio"
    if not audio_dir.is_dir():
        return {"clips": [], "count": 0}
    files = sorted(
        (p for p in audio_dir.glob("*.wav") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[:50]
    clips = [
        {
            "name": p.name,
            "path": voice_svc_relative(p),
            "size_bytes": p.stat().st_size,
            "modified_at": datetime.fromtimestamp(p.stat().st_mtime, UTC).isoformat(),
        }
        for p in files
    ]
    return {"clips": clips, "count": len(clips)}


def voice_svc_relative(p: Path) -> str:
    try:
        return p.resolve().relative_to(
            Path(get_settings().assets_dir).resolve().parent
        ).as_posix()
    except ValueError:
        return p.as_posix()


@router.post("/voice/preview")
def voice_preview(payload: VoicePreviewRequest):
    """Render ``text`` to speech locally and return the playable path.

    Draft-safe by construction: the text is spoken and written to disk. Nothing is sent
    anywhere and nothing enters the approval queue.
    """
    if read_kill_switch():
        raise HTTPException(status_code=409, detail="kill switch is active")
    text = (payload.text or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail="text is required")

    try:
        spoken = voice_svc.sanitize_text(text)
        language, mood = voice_svc.resolve_voice_defaults(
            payload.persona_slug, payload.language, payload.mood
        )
    except voice_svc.VoiceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    engine = (payload.engine or get_settings().tts_engine or "auto").strip().lower()
    voice = payload.voice or get_settings().tts_voice
    digest = hashlib.sha1(
        f"{engine}:{language}:{mood}:{voice}:{spoken}".encode()
    ).hexdigest()[:10]
    out = Path(get_settings().assets_dir) / "audio" / f"voiceover-{digest}.wav"

    try:
        result = voice_svc.synthesize(
            spoken, out, voice=voice, engine=engine, language=language, mood=mood
        )
    except voice_svc.VoiceError as exc:
        # 503: the engine is missing/disabled, which is an environment problem, not a
        # bad request — the UI shows this text verbatim next to the bootstrap command.
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    log.info("voice preview %s engine=%s lang=%s mood=%s chars=%s dur=%ss",
             result.voice, result.engine, result.language, result.mood,
             result.chars, result.duration_s)
    return {
        "path": result.path,
        "url": "/" + result.path.lstrip("/"),   # /assets/audio/voiceover-....wav
        "voice": result.voice,
        "engine": result.engine,
        "language": result.language,
        "mood": result.mood,
        "chars": result.chars,
        "duration_s": result.duration_s,
        "size_bytes": result.size_bytes,
        "persona_slug": payload.persona_slug,
        "message": "Rendered locally on this machine. Nothing was uploaded and nothing published.",
    }


@router.get("/voice/videos")
def voice_videos(limit: int = 50):
    """Local video drafts under assets/, newest first. Nothing is uploaded."""
    videos = reel_mux_svc.list_reel_videos(limit)
    return {"videos": videos, "count": len(videos)}


@router.post("/voice/mux")
def voice_mux(payload: VoiceMuxRequest):
    """Assemble a local reel draft: copy the video stream, mux the Piper WAV as AAC.

    Draft-safe by construction: writes only ``assets/reels/`` on this machine.
    Nothing is queued, approved, uploaded or published. Kill switch → 409,
    missing ffmpeg → 503, bad inputs → 422.
    """
    if read_kill_switch():
        raise HTTPException(status_code=409, detail="kill switch is active")
    try:
        result = reel_mux_svc.mux(payload.video, payload.audio)
    except reel_mux_svc.MuxUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except reel_mux_svc.MuxError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    log.info("reel mux %s <- %s (%s bytes)", result.path, result.audio, result.size_bytes)
    return {
        "path": result.path,
        "url": "/" + result.path,          # /assets/reels/reel-….mp4
        "video": result.video,
        "audio": result.audio,
        "size_bytes": result.size_bytes,
        "probe": result.probe,
        "message": "Assembled locally on this machine. Nothing was uploaded, approved or published.",
    }
