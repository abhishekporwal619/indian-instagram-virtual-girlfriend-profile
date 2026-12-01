"""Browser publishing API endpoints (docs/ARCHITECTURE.md section 8)."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session

from ..config import get_settings
from ..db import get_engine
from ..services.browser_publish import publisher, CalibrationSession

log = logging.getLogger("studio.api.browser")

router = APIRouter(prefix="/api/browser", tags=["browser"])


class PublishRequest(BaseModel):
    content_id: str
    window_title: str = "Instagram"
    schedule_at: str | None = None  # ISO format or "MM/DD/YYYY HH:MM AM/PM"


class CalibrationUpdate(BaseModel):
    points: dict[str, dict[str, float]]  # {name: {x_frac, y_frac}}


@router.get("/calibration")
async def get_calibration():
    """Return current calibration points."""
    return publisher.get_calibration()


@router.post("/calibration")
async def update_calibration(body: CalibrationUpdate):
    """Update calibration points (fractions of window client rect)."""
    try:
        publisher.update_calibration(body.points)
        return {"ok": True, "calibration": publisher.get_calibration()}
    except Exception as e:
        raise HTTPException(400, f"Invalid calibration: {e}")


@router.post("/calibrate/interactive")
async def start_interactive_calibration(window_title: str = "Instagram"):
    """Start interactive calibration session.

    This blocks until the user clicks all points or presses ESC.
    Run this from a terminal where the backend has access to the display.
    """
    try:
        session = CalibrationSession(publisher)
        session.start(window_title)
        return {"ok": True, "calibration": publisher.get_calibration()}
    except Exception as e:
        raise HTTPException(500, f"Calibration failed: {e}")


@router.post("/publish")
async def publish_reel(request: Request, body: PublishRequest):
    """Publish a staged reel via browser automation.

    Requires: content_id must be in 'staged' state with video_path and caption.
    """
    content_svc = request.app.state.content_svc
    item = content_svc.get(body.content_id)
    if not item:
        raise HTTPException(404, "Content item not found")

    if item.status != "staged":
        raise HTTPException(400, f"Item must be 'staged', not '{item.status}'")

    if not item.video_path:
        raise HTTPException(400, "No video_path on content item")

    video_path = Path(get_settings().assets_dir) / item.video_path
    if not video_path.exists():
        raise HTTPException(404, f"Video file not found: {video_path}")

    caption = item.caption_text or ""

    ok, msg = publisher.publish_reel(
        video_path=str(video_path),
        caption=caption,
        schedule_at=body.schedule_at,
        window_title=body.window_title,
    )

    if ok:
        # Move to published
        content_svc.update_status(body.content_id, "published", posted_at=None)
        from ..audit import append_audit
        from sqlmodel import Session

        with Session(get_engine()) as session:
            append_audit(session, actor="browser", action="browser_publish", subject_type="content", subject_id=body.content_id, detail={"window_title": body.window_title})
        return {"ok": True, "message": msg}
    else:
        # Move to failed
        content_svc.update_status(body.content_id, "failed", posted_at=None)
        from ..audit import append_audit
        from sqlmodel import Session

        with Session(get_engine()) as session:
            append_audit(session, actor="browser", action="browser_publish_failed", subject_type="content", subject_id=body.content_id, detail={"error": msg})
        raise HTTPException(500, f"Publish failed: {msg}")


@router.get("/window/find")
async def find_window(title_substring: str = "Instagram"):
    """Locate a browser window by title substring."""
    w = publisher.find_window(title_substring)
    if not w:
        raise HTTPException(404, f"No visible window matching '{title_substring}'")
    return {
        "title": w.title,
        "left": w.left,
        "top": w.top,
        "width": w.width,
        "height": w.height,
    }


@router.post("/window/activate")
async def activate_window(title_substring: str = "Instagram"):
    """Activate (focus) a browser window."""
    if not publisher.find_window(title_substring):
        raise HTTPException(404, f"No visible window matching '{title_substring}'")
    ok = publisher.activate()
    return {"ok": ok}