"""Blender render support — local headless rendering into the approval queue.

This module never talks to a platform. It runs a trusted .blend file from
``assets/blender`` through the local Blender CLI, labels the PNG, runs the same
safety/content gates as ComfyUI renders, and creates a *draft* that still needs
explicit user approval. There is no auto-approve and no unattended publish.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlmodel import Session

from ..audit import append_audit
from ..config import PROJECT_ROOT, get_settings
from ..models import ApprovalQueue, ContentItem
from . import guardrails
from .consistency import phash_of
from .content_gate import ContentGate
from .content_service import _engine, _persona_by_slug
from .labeling import burn_label, sidecar_path_for
from .safety import check as safety_check

_SAFE_STEM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_DISCLOSURE = "I'm an AI-generated character — fictional, openly labeled."


def safe_stem(name: str) -> str:
    """Reject path traversal and odd filenames; only a bare .blend stem is allowed."""
    raw = str(name)
    if Path(raw).name != raw:
        raise ValueError(f"invalid Blender scene name {name!r}; use letters, digits, - or _")
    stem = Path(raw).stem
    if not _SAFE_STEM.fullmatch(stem):
        raise ValueError(f"invalid Blender scene name {name!r}; use letters, digits, - or _")
    return stem


def _candidates() -> list[str]:
    """Known Windows install locations, newest Blender-Foundation folder first."""
    out: list[str] = []
    program_files = Path("C:/Program Files/Blender Foundation")
    if program_files.is_dir():
        out.extend(
            str(p / "blender.exe")
            for p in sorted(program_files.glob("Blender *"), reverse=True)
            if (p / "blender.exe").is_file()
        )
    steam = Path("C:/Program Files (x86)/Steam/steamapps/common/Blender/blender.exe")
    if steam.is_file():
        out.append(str(steam))
    local = Path.home() / "AppData/Local/Programs/Blender Foundation"
    if local.is_dir():
        out.extend(
            str(p / "blender.exe")
            for p in sorted(local.glob("Blender *"), reverse=True)
            if (p / "blender.exe").is_file()
        )
    return out


def find_blender() -> str:
    """Return an executable path, or '' when Blender is not installed."""
    s = get_settings()
    if s.blender_bin:
        configured = Path(s.blender_bin)
        if not configured.is_file():
            raise RuntimeError(
                f"STUDIO_BLENDER_BIN points at a missing file: {configured}"
            )
        return str(configured)
    found = shutil.which("blender") or shutil.which("blender.exe")
    if found:
        return found
    for candidate in _candidates():
        if Path(candidate).is_file():
            return candidate
    return ""


def blender_version(binary: str | None = None) -> str:
    binary = binary or find_blender()
    if not binary:
        return ""
    try:
        proc = subprocess.run(
            [binary, "--version"], capture_output=True, text=True, timeout=20, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return (proc.stdout or proc.stderr).splitlines()[0].strip() if (proc.stdout or proc.stderr) else "unknown"


def list_scenes() -> list[dict]:
    s = get_settings()
    scenes_dir = s.blender_scenes_dir
    if not scenes_dir.is_dir():
        return []
    rows: list[dict] = []
    for path in sorted(scenes_dir.glob("*.blend")):
        preview = scenes_dir / f"{path.stem}_preview.png"
        rows.append({
            "name": path.stem,
            "file": path.name,
            "size_bytes": path.stat().st_size,
            "preview": f"/assets/blender/{preview.name}" if preview.is_file() else "",
        })
    return rows


def status() -> dict:
    binary = find_blender()
    return {
        "installed": bool(binary),
        "binary": binary,
        "version": blender_version(binary) if binary else "",
        "scenes": list_scenes(),
        "output_dir": str(get_settings().blender_output_dir),
        "approval_required": guardrails.require_approval(),
        "unattended_publish": False,
        "guardrails": "on" if guardrails.enabled() else "off",
    }


def _rendered_png(raw_base: Path) -> Path | None:
    matches = sorted(raw_base.parent.glob(raw_base.name + "*.png"))
    return matches[0] if matches else None


def _verdict_dict(verdict) -> dict:
    if isinstance(verdict, dict):  # test doubles may return a plain mapping
        return {
            "safe": bool(verdict.get("safe", True)),
            "nsfw_prob": float(verdict.get("nsfw_prob", 0.0)),
            "threshold": float(verdict.get("threshold", 1.0)),
            "error": verdict.get("error"),
        }
    return {
        "safe": bool(verdict.safe),
        "nsfw_prob": float(verdict.nsfw_prob),
        "threshold": float(verdict.threshold),
        "error": verdict.error,
    }


def render_scene_job(scene: str, persona_slug: str, prompt: str | None = None,
                     actor: str = "user", kind: str | None = None, **_extra) -> dict:
    """Worker entry point. Render one frame, label it, and queue a draft for approval."""
    s = get_settings()
    safety_on = guardrails.require_safety(s)
    gate_on = guardrails.require_content_gate(s)
    label_on = guardrails.require_label(s)
    approval_on = guardrails.require_approval(s)
    overrides_off = not guardrails.enabled(s)
    if guardrails.halted(s):
        raise RuntimeError("global kill switch is on; Blender renders are halted")
    stem = safe_stem(scene)
    scene_path = s.blender_scenes_dir / f"{stem}.blend"
    if not scene_path.is_file():
        raise FileNotFoundError(f"unknown Blender scene {stem!r}")

    binary = find_blender()
    if not binary:
        raise RuntimeError("Blender executable not found; set STUDIO_BLENDER_BIN")

    version = blender_version(binary)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = s.blender_output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_base = out_dir / f"{stem}_{stamp}_"
    cmd = [
        binary, "--background", str(scene_path),
        "--render-output", str(raw_base) + "####",
        "--render-format", "PNG", "--render-frame", "1",
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, check=False,
        timeout=s.blender_render_timeout_s, cwd=str(PROJECT_ROOT),
    )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-600:]
        raise RuntimeError(f"Blender render failed (exit {proc.returncode}): {tail}")

    raw = _rendered_png(raw_base)
    if raw is None or raw.stat().st_size == 0:
        raise RuntimeError("Blender exited successfully but produced no PNG")

    if safety_on:
        verdict = _verdict_dict(safety_check(raw))
        unavailable = verdict["error"] is not None and not s.safety_required
        verdict_name = "safety_skipped_unavailable" if unavailable else (
            "pass" if verdict["safe"] else "unsafe"
        )
    else:
        verdict = {"safe": True, "nsfw_prob": 0.0,
                   "threshold": float(s.safety_threshold), "error": None}
        unavailable = False
        verdict_name = "bypassed"
    with Session(_engine()) as session:
        append_audit(
            session, actor=actor, action="safety", subject_type="blender_scene",
            subject_id=stem,
            payload={"p_nsfw": round(verdict["nsfw_prob"], 6),
                     "threshold": verdict["threshold"]},
            detail={"verdict": verdict_name, "error": verdict["error"],
                    "guardrails": "off" if overrides_off else "on"},
        )
        if safety_on and not verdict["safe"] and not unavailable:
            session.commit()
            raise RuntimeError("Blender render rejected by the safety filter")

        persona = _persona_by_slug(session, persona_slug)
        if guardrails.persona_killed(persona, s):
            raise RuntimeError(f"persona {persona.slug!r} is not active")

        text = (prompt or "").strip()
        caption = f"{text}\n\n{_DISCLOSURE}" if text else _DISCLOSURE
        if not label_on:
            caption = text
        if gate_on:
            gate_result = ContentGate(session, persona).score(caption, "image")
            gate_passed = gate_result.passed
            gate_violations = list(gate_result.violations)
        else:
            # Gate overridden: record "not evaluated" (None) rather than a fake pass.
            gate_passed = None
            gate_violations = []

        storage_root = s.assets_dir.parent
        if label_on:
            label_path = out_dir / f"{stem}_{stamp}_labeled.png"
            burn_label(raw, label_path, persona=persona.slug, seed=0, model_hash=version)
            sidecar = sidecar_path_for(label_path)
            rel_image = label_path.relative_to(storage_root).as_posix()
            c2pa_rel = sidecar.relative_to(storage_root).as_posix()
        else:
            rel_image = raw.relative_to(storage_root).as_posix()
            c2pa_rel = ""
        item = ContentItem(
            persona_id=persona.id,
            kind="image",
            status="draft" if gate_passed is not False else "rejected",
            payload_path=rel_image,
            caption=caption,
            disclosure=label_on,
            disclosure_label_path=rel_image if label_on else "",
            seed=0,
            full_prompt=f"Blender scene: {stem}. {text}".strip(),
            model_hash=f"blender:{version}",
            consistency_score=None,
            dedupe_phash=phash_of(raw),
            c2pa_path=c2pa_rel,
            detail={
                "source": "blender",
                "staging_only": True,
                "persona_media": False,
                "scene": stem,
                "raw_render": rel_image,
                "gate_passed": gate_passed,
                "gate_bypassed": gate_passed is None,
                "approval_required": approval_on,
                "approval_queue": approval_on,
                "ai_label": label_on,
                "safety_filter": safety_on,
                "content_gate": gate_on,
                "guardrails": "off" if overrides_off else "on",
                "bypassed": list(guardrails.OVERRIDABLE) if overrides_off else [],
                "unattended_publish": False,
            },
        )
        session.add(item)
        session.flush()
        content_id = item.id
        final_status = item.status
        append_audit(session, actor=actor, action="blender_render",
                     subject_type="content_item", subject_id=item.id,
                     payload={"scene": stem, "version": version,
                              "gate_passed": gate_passed},
                     detail={"source": "blender", "safety": verdict_name})
        append_audit(session, actor=actor,
                     action="label" if label_on else "guardrail_bypass",
                     subject_type="content_item", subject_id=item.id,
                     payload={"label": "AI-GENERATED" if label_on else "label_bypassed",
                              "path": rel_image, "c2pa_path": item.c2pa_path},
                     detail={"source": "blender",
                             "guardrails": "on" if guardrails.enabled(s) else "off"})
        if gate_passed and approval_on:
            session.add(ApprovalQueue(
                content_item_id=item.id, status="pending",
                expires_at=datetime.now(UTC) + timedelta(days=7),
            ))
            append_audit(session, actor=actor, action="queue", subject_type="content_item",
                         subject_id=item.id, payload={"source": "blender"})
        elif gate_passed is False:
            append_audit(session, actor=actor, action="reject",
                         subject_type="content_item", subject_id=item.id,
                         payload={"reason": "content_gate", "violations": gate_violations})
        else:
            append_audit(session, actor=actor, action="guardrail_bypass",
                         subject_type="content_item", subject_id=item.id,
                         payload={"reason": "approval_queue_bypassed", "status": item.status},
                         detail={"bypassed": list(guardrails.OVERRIDABLE)})
        session.commit()

    return {
        "content_id": content_id,
        "scene": stem,
        "status": final_status,
        "image": rel_image,
        "safety": verdict_name,
        "gate_passed": gate_passed,
        "gate_bypassed": gate_passed is None,
        "guardrails": "off" if overrides_off else "on",
        "disclosure": label_on,
    }
