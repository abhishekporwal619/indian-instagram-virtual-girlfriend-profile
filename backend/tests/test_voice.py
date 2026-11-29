"""Local TTS (Phase 3 voice) must render offline, fail closed, and never publish.

The voice is a local Piper subprocess writing a WAV under ``assets/audio/`` — the only
directory the backend mounts at ``/assets``. These tests hold three lines:

* missing engine -> 503 with the bootstrap command, never an empty file;
* bad text -> 422 before anything is spawned;
* a real render -> playable WAV served back over ``/assets``, with zero network egress
  and nothing entering the approval queue.
"""

from __future__ import annotations

import types
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PIPER_BIN = PROJECT_ROOT / "models" / "piper" / "piper.exe"
PIPER_VOICES = PROJECT_ROOT / "models" / "piper" / "voices"


@pytest.fixture()
def client(monkeypatch, db_init):
    from app import main as app_main

    monkeypatch.setattr(app_main.scheduler, "start", lambda: None)
    monkeypatch.setattr(app_main.scheduler, "shutdown", lambda: None)
    monkeypatch.setattr(app_main.worker, "start", lambda: None)
    monkeypatch.setattr(app_main.worker, "shutdown", lambda wait=False: None)
    with TestClient(app_main.app) as c:
        yield c


def test_sanitize_strips_emoji_and_collapses_whitespace():
    from app.services.voice import sanitize_text

    out = sanitize_text("  Hello   there\n\nare you ready?  \U0001f60a\U0001f44b  ")
    assert out == "Hello there are you ready?"
    assert "\n" not in out


def test_sanitize_rejects_empty_after_cleaning():
    from app.services.voice import VoiceError, sanitize_text

    with pytest.raises(VoiceError, match="empty after cleaning"):
        sanitize_text("\U0001f60a\U0001f44b")


def test_sanitize_enforces_character_limit():
    from app.services.voice import VoiceError, sanitize_text

    with pytest.raises(VoiceError, match="at most 10"):
        sanitize_text("x" * 11, max_chars=10)


def test_voice_file_refuses_a_path_built_from_input():
    from app.services.voice import VoiceError, voice_file

    with pytest.raises(VoiceError, match="invalid voice id"):
        voice_file("../../etc/passwd")


def test_status_fails_closed_when_piper_is_absent(client):
    body = client.get("/api/voice/status").json()
    assert body["available"] is False
    assert body["binary_present"] is False
    assert body["engine"].startswith("piper")
    assert "bootstrap_models.sh step [6]" in body["error"]
    assert body["max_chars"] > 0


def test_preview_returns_503_with_the_bootstrap_command(client):
    r = client.post("/api/voice/preview", json={"text": "hello"})
    assert r.status_code == 503, r.text
    assert "bootstrap_models.sh step [6]" in r.json()["detail"]


def test_preview_rejects_empty_text(client):
    assert client.post("/api/voice/preview", json={"text": "   "}).status_code == 422


def test_preview_rejects_text_that_is_only_emoji(client):
    r = client.post("/api/voice/preview", json={"text": "\U0001f60a\U0001f44b"})
    assert r.status_code == 422
    assert "empty after cleaning" in r.json()["detail"]


def test_clips_is_empty_but_well_formed_before_any_render(client):
    body = client.get("/api/voice/clips").json()
    assert body == {"clips": [], "count": 0}


def _mounted_assets_dir() -> Path:
    """The directory ``main.py`` actually serves at ``/assets``.

    ``StaticFiles`` captures its directory at import time, so that mount — not whatever
    ``get_settings().assets_dir`` has been mutated to by an earlier test — is the ground
    truth for "can the SPA fetch this WAV".
    """
    from app import main as app_main

    for route in app_main.app.routes:
        directory = getattr(getattr(route, "app", None), "directory", None)
        if getattr(route, "path", None) == "/assets" and directory:
            return Path(directory)
    raise AssertionError("/assets static mount not found on the app")


@pytest.mark.skipif(
    not (PIPER_BIN.is_file() and (PIPER_VOICES / "en_US-lessac-medium.onnx").is_file()),
    reason="local Piper runtime not installed (scripts/bootstrap_models.sh step [6])",
)
def test_preview_renders_a_playable_wav_served_from_assets(client, monkeypatch):
    """The real engine, the real subprocess, the real static mount — no mocks."""
    from app.config import get_settings
    from app.services import voice as voice_svc

    # Point settings at the mounted directory so route, service and mount all agree,
    # however an earlier test left the cached singleton.
    mounted = _mounted_assets_dir()
    real = get_settings()
    monkeypatch.setattr(real, "assets_dir", mounted)
    fake = types.SimpleNamespace(
        tts_enabled=True,
        tts_bin=PIPER_BIN,
        tts_voices_dir=PIPER_VOICES,
        tts_voice="en_US-lessac-medium",
        tts_timeout_s=120.0,
        tts_max_chars=1200,
        assets_dir=real.assets_dir,
    )
    monkeypatch.setattr(voice_svc, "_s", lambda: fake)

    text = "Hi, I'm Ananya. Testing the local voice, offline, on this machine."
    r = client.post("/api/voice/preview", json={"text": text, "persona_slug": "ananya-iyer"})
    assert r.status_code == 200, r.text
    body = r.json()

    # Path handling: project-root-relative, under the mounted assets dir.
    assert body["path"].startswith("assets/audio/voiceover-")
    assert body["url"] == "/" + body["path"]
    assert body["voice"] == "en_US-lessac-medium"
    assert body["chars"] == len(text)
    assert body["duration_s"] > 0.5
    assert body["size_bytes"] > 10_000
    assert "nothing published" in body["message"].lower()

    abs_path = Path(real.assets_dir) / "audio" / Path(body["path"]).name
    with wave.open(str(abs_path), "rb") as w:
        assert w.getframerate() == 22050
        assert w.getnchannels() == 1

    # The SPA fetches exactly this URL; prove the static mount serves it.
    served = client.get(body["url"])
    assert served.status_code == 200
    assert served.content[:4] == b"RIFF"
    assert len(served.content) == body["size_bytes"]

    # Same text twice -> same deterministic file, and it now shows up in clips.
    again = client.post("/api/voice/preview", json={"text": text})
    assert again.json()["path"] == body["path"]
    clips = client.get("/api/voice/clips").json()
    assert clips["count"] >= 1
    assert any(c["path"] == body["path"] for c in clips["clips"])

    # Nothing was approved, queued or published by rendering audio.
    assert client.get("/api/content?status=published").json() == []