"""Phase 3 reel assembly tests: local ffmpeg mux, no publishing, no path escapes.

Every test uses a throwaway assets dir (conftest) and a real ffmpeg binary from
PATH. The endpoint must write only under assets/reels/, serve the file through
the existing /assets mount, and leave the DB/approval queue untouched.
"""
from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    with TestClient(app_main.app) as c:
        c.post("/kill-switch", json={"global_kill": False, "kill": False})
        yield c


@pytest.fixture()
def sources(studio_env):
    """A 1s test video and a 0.5s Piper-shaped WAV inside the temp assets dir."""
    from app.config import get_settings

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not on PATH")

    assets = Path(get_settings().assets_dir)
    video_dir = assets / "personas" / "demo"
    audio_dir = assets / "audio"
    video_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    video = video_dir / "draft.mp4"
    subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "color=c=blue:s=128x72:d=1:r=5",
         "-pix_fmt", "yuv420p", str(video)],
        check=True, capture_output=True,
    )

    audio = audio_dir / "voice.wav"
    rate = 22050
    with wave.open(str(audio), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        frames = b"".join(
            struct.pack("<h", int(12000 * math.sin(2 * math.pi * 220 * i / rate)))
            for i in range(rate // 2)
        )
        wav.writeframes(frames)

    yield {"video": "assets/personas/demo/draft.mp4", "audio": "assets/audio/voice.wav"}

    # studio_env is session-scoped: leave the shared assets dir exactly as found.
    audio.unlink(missing_ok=True)
    video.unlink(missing_ok=True)
    for output in (assets / "reels").glob("reel-*.mp4"):
        output.unlink()


def test_mux_creates_local_mp4_with_both_streams(client, sources):
    response = client.post("/api/voice/mux", json=sources)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["path"].startswith("assets/reels/reel-")
    assert data["url"] == "/" + data["path"]
    assert data["video"] == sources["video"]
    assert data["audio"] == sources["audio"]
    assert "nothing was uploaded" in data["message"].lower()

    # TestClient mounts /assets at import time; other tests can reload settings,
    # so assert the artifact itself here and check HTTP serving in the live smoke.
    from app.config import get_settings
    output = Path(get_settings().assets_dir) / "reels" / Path(data["path"]).name
    assert output.is_file()
    assert b"ftyp" in output.read_bytes()[:16]

    probe_bin = shutil.which("ffprobe")
    if probe_bin:
        probe = json.loads(subprocess.run(
            [probe_bin, "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,codec_name", "-of", "json", str(output)],
            capture_output=True, text=True, check=True,
        ).stdout)
        types = [s["codec_type"] for s in probe["streams"]]
        assert "video" in types and "audio" in types
        assert data["probe"]["audio_codec"] == "aac"
        assert 0.8 < float(probe["format"]["duration"]) < 1.5



def test_mux_is_idempotent_and_draft_only(client, sources):
    first = client.post("/api/voice/mux", json=sources).json()
    second = client.post("/api/voice/mux", json=sources).json()
    assert first["path"] == second["path"]
    from app.config import get_settings
    output = Path(get_settings().assets_dir) / "reels" / Path(first["path"]).name
    assert output.is_file()

    # No approval row, no content row, no queued publish was created.
    from sqlmodel import Session, select
    from app.db import get_engine
    from app.models import ApprovalQueue
    with Session(get_engine()) as session:
        assert len(session.exec(select(ApprovalQueue)).all()) == 0


def test_mux_rejects_paths_outside_assets_and_wrong_types(client, sources, studio_env):
    outside = Path(studio_env) / "outside.mp4"
    outside.write_bytes(b"not a video")
    bad_video = client.post("/api/voice/mux", json={**sources, "video": "../../outside.mp4"})
    assert bad_video.status_code == 422
    assert "inside assets" in bad_video.json()["detail"]

    missing = client.post("/api/voice/mux", json={**sources, "audio": "assets/audio/nope.wav"})
    assert missing.status_code == 422
    assert "not found" in missing.json()["detail"]

    wrong_type = client.post("/api/voice/mux", json={**sources, "audio": sources["video"]})
    assert wrong_type.status_code == 422
    assert ".wav" in wrong_type.json()["detail"]


def test_mux_fails_closed(client, sources, monkeypatch):
    from app.services import reel_mux

    client.post("/api/kill-switch", json={"global_kill": True, "kill": True})
    killed = client.post("/api/voice/mux", json=sources)
    assert killed.status_code == 409
    client.post("/api/kill-switch", json={"global_kill": False, "kill": False})

    monkeypatch.setattr(reel_mux, "ffmpeg_path", lambda: None)
    unavailable = client.post("/api/voice/mux", json=sources)
    assert unavailable.status_code == 503
    assert "ffmpeg" in unavailable.json()["detail"].lower()


def test_voice_videos_and_status_expose_local_assembly(client, sources):
    videos = client.get("/api/voice/videos")
    assert videos.status_code == 200
    assert videos.json()["count"] >= 1
    assert sources["video"] in [v["path"] for v in videos.json()["videos"]]

    status = client.get("/api/voice/status")
    assert status.status_code == 200
    assert status.json()["mux"]["available"] is True
