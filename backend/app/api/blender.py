"""HTTP surface for local Blender renders (drafts only)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..services import blender as blender_svc

router = APIRouter(prefix="/api/blender", tags=["blender"])


class BlenderRenderBody(BaseModel):
    scene: str
    persona_slug: str
    prompt: str | None = None


@router.get("/status")
def get_status() -> dict:
    """Blender availability, discovered scenes, and approval guardrails."""
    return blender_svc.status()


@router.post("/render")
def render(body: BlenderRenderBody, request: Request) -> dict:
    """Queue a headless Blender render; the result lands in the approval queue as a draft."""
    try:
        stem = blender_svc.safe_stem(body.scene)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not (blender_svc.get_settings().blender_scenes_dir / f"{stem}.blend").is_file():
        raise HTTPException(404, f"unknown Blender scene {stem!r}")
    job_id = request.app.state.worker.submit(
        blender_svc.render_scene_job,
        scene=stem,
        persona_slug=body.persona_slug,
        prompt=body.prompt or "",
        actor="user",
        kind="blender_render",
    )
    return {"job_id": job_id, "status": "queued", "scene": stem}
