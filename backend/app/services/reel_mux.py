"""Phase 3 reel assembly: mux a locally-rendered Piper WAV onto a local video.

Local-only and approval-neutral. This writes an MP4 under ``assets/reels/``; it
does not touch the database, the approval queue, or any network client. A human
still has to approve and publish through the Graph API path. ``ffmpeg``/``ffprobe``
are invoked from the host PATH, the same way ``video_fallback.py`` uses ffmpeg.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..config import get_settings

VIDEO_SUFFIXES = {".mp4", ".mov", ".webm"}


class MuxError(RuntimeError):
    """Bad input or a failed ffmpeg run — reported as 422."""


class MuxUnavailable(MuxError):
    """ffmpeg is not installed — reported as 503."""


@dataclass(frozen=True)
class MuxResult:
    path: str                       # relative, e.g. assets/reels/reel-abc123.mp4
    video: str                      # source video path, relative to the project
    audio: str                      # source WAV path, relative to the project
    size_bytes: int
    probe: dict = field(default_factory=dict)


def _roots() -> tuple[Path, Path]:
    """(assets root, project root). Paths are derived from settings, not callers."""
    assets = Path(get_settings().assets_dir).resolve()
    return assets, assets.parent


def _rel(path: Path) -> str:
    """Forward-slash path relative to the project root (never an absolute path)."""
    try:
        rel = path.resolve().relative_to(_roots()[1])
    except ValueError as exc:
        raise MuxError("path must point to a file inside assets/") from exc
    return rel.as_posix()


def _asset_file(value: str, expected_suffix: set[str] | None = None) -> Path:
    """Resolve a caller-supplied asset path, allowing only files inside assets/."""
    if not isinstance(value, str) or not value.strip():
        raise MuxError("path is required")
    raw = value.strip().replace("\\", "/")
    if raw.startswith("/assets/"):
        raw = raw[len("/assets/"):]
    assets, project = _roots()
    candidate = Path(raw)
    candidate = candidate if candidate.is_absolute() else project / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(assets)
    except ValueError as exc:
        raise MuxError("path must point to a file inside assets/") from exc
    if not resolved.is_file():
        raise MuxError(f"file not found: {value}")
    if expected_suffix and resolved.suffix.lower() not in expected_suffix:
        raise MuxError("voiceover must be a local .wav file")
    return resolved


def ffmpeg_path() -> str | None:
    """ffmpeg binary on PATH, or None when the host does not have it."""
    return shutil.which("ffmpeg")


def list_reel_videos(limit: int = 50) -> list[dict]:
    """Video drafts already on disk under assets/, newest first. Never scans outside."""
    assets, _ = _roots()
    if not assets.is_dir():
        return []
    found: list[dict] = []
    for path in assets.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in VIDEO_SUFFIXES:
            continue
        if "reels" in path.relative_to(assets).parts:  # do not re-mux our own output
            continue
        stat = path.stat()
        found.append({
            "name": path.name,
            "path": _rel(path),
            "size_bytes": stat.st_size,
            "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        })
    found.sort(key=lambda row: row["modified_at"], reverse=True)
    return found[:max(1, min(int(limit), 200))]


def _probe(path: Path) -> dict:
    """Ask ffprobe for stream/duration facts. Empty dict when ffprobe is absent."""
    binary = shutil.which("ffprobe")
    if not binary:
        return {}
    try:
        proc = subprocess.run(
            [binary, "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,codec_name",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=30, check=False,
        )
        if proc.returncode != 0:
            return {}
        data = json.loads(proc.stdout or "{}")
        streams = data.get("streams", [])
        duration = data.get("format", {}).get("duration")
        return {
            "duration_s": float(duration) if duration not in (None, "N/A") else None,
            "video_streams": sum(1 for s in streams if s.get("codec_type") == "video"),
            "audio_streams": sum(1 for s in streams if s.get("codec_type") == "audio"),
            "audio_codec": next(
                (s.get("codec_name") for s in streams if s.get("codec_type") == "audio"), None
            ),
        }
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def mux(video: str, audio: str) -> MuxResult:
    """Copy the video stream, encode the WAV as AAC, write assets/reels/*.mp4.

    The output name is a digest of the two source files, so repeating the same
    request replaces a deterministic draft rather than accumulating duplicates.
    """
    binary = ffmpeg_path()
    if not binary:
        raise MuxUnavailable(
            "ffmpeg is not on PATH; nothing was assembled. Install ffmpeg and restart the backend."
        )
    video_file = _asset_file(video, VIDEO_SUFFIXES)
    audio_file = _asset_file(audio, {".wav"})

    digest_input = f"{_rel(video_file)}|{video_file.stat().st_size}|{_rel(audio_file)}|{audio_file.stat().st_mtime_ns}"
    digest = hashlib.sha1(digest_input.encode("utf-8")).hexdigest()[:12]
    out_dir = _roots()[0] / "reels"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"reel-{digest}.mp4"
    staging = out_dir / f".reel-{digest}.part.mp4"

    cmd = [
        binary, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(video_file), "-i", str(audio_file),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
        "-af", "apad", "-shortest", "-movflags", "+faststart",
        str(staging),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
        if proc.returncode != 0 or not staging.is_file() or staging.stat().st_size == 0:
            tail = (proc.stderr or "").strip()[-400:]
            raise MuxError(f"ffmpeg failed to assemble the reel: {tail or 'no output'}")
        probe = _probe(staging)
        if probe and (probe.get("audio_streams", 0) < 1 or probe.get("video_streams", 0) < 1):
            raise MuxError("ffmpeg output is missing a video or audio stream; nothing was saved")
        os.replace(staging, out)
    except subprocess.TimeoutExpired as exc:
        raise MuxError("ffmpeg timed out after 180s; nothing was saved") from exc
    finally:
        if staging.exists():
            staging.unlink()

    return MuxResult(
        path=_rel(out),
        video=_rel(video_file),
        audio=_rel(audio_file),
        size_bytes=out.stat().st_size,
        probe=probe,
    )
