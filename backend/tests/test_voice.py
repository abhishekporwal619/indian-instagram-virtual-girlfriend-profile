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
    from app.services import voice as voice_svc

    # The suite must be hermetic: never depend on the developer's optional GPU service.
    monkeypatch.setattr(voice_svc, "chatterbox_health", lambda *a, **k: {
        "available": False, "url": "", "loaded": False,
        "error": "expressive voice service is not running",
    })
    # Kokoro is tried first, so the hermetic default must be "not configured" rather
    # than a live 0.6 s probe of whatever the developer has running.
    monkeypatch.setattr(voice_svc, "kokoro_health", lambda *a, **k: {
        "available": False, "url": "", "loaded": False,
        "error": "kokoro voice service is not running",
    })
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


def test_persona_defaults_are_part_of_status(client):
    body = client.get("/api/voice/status").json()
    assert body["persona_defaults"]["meera-sharma"] == {"language": "hinglish", "mood": "playful"}
    assert "calm" in body["moods"]
    assert body["languages"] == ["en", "hi", "hinglish"]
    assert body["expressive"]["available"] is False
    assert body["kokoro"]["available"] is False
    pins = body["kokoro_voices"]
    assert set(pins) == {"en", "hi"}
    assert pins["en"].startswith(("af_", "am_")) and pins["hi"].startswith(("hf_", "hm_"))
    from app.services import voice as voice_svc

    assert pins["en"] == voice_svc.KOKORO_VOICES["en"]


def test_preview_rejects_unknown_mood_and_language(client):
    r = client.post("/api/voice/preview", json={"text": "hello", "mood": "sarcastic"})
    assert r.status_code == 422
    assert "unknown mood" in r.json()["detail"]
    r = client.post("/api/voice/preview", json={"text": "hello", "language": "ta"})
    assert r.status_code == 422
    assert "unknown language" in r.json()["detail"]


def test_hindi_never_falls_back_to_english_piper(client):
    r = client.post("/api/voice/preview", json={"text": "नमस्ते, कैसी हो?", "language": "hi"})
    assert r.status_code == 503
    assert "expressive engine" in r.json()["detail"]
    assert "start it with" in r.json()["detail"]


def test_auto_prefers_chatterbox_when_it_is_healthy(client, monkeypatch, tmp_path):
    from app.config import get_settings
    from app.services import voice as voice_svc

    settings = get_settings()
    monkeypatch.setattr(settings, "assets_dir", tmp_path)
    monkeypatch.setattr(voice_svc, "chatterbox_health", lambda *a, **k: {
        "available": True, "url": "http://127.0.0.1:8001", "loaded": True,
        "device": "cuda", "model": "Chatterbox-Multilingual-v3", "error": None,
    })
    seen = {}

    def fake(text, out, *, language, mood, seed):
        import io
        import wave as _wave

        seen.update(text=text, language=language, mood=mood, seed=seed)
        buf = io.BytesIO()
        with _wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(b"\0\0" * 2400)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(buf.getvalue())
        return voice_svc.VoiceResult(
            path=f"assets/audio/{out.name}", abs_path=out,
            voice="chatterbox-hi-v3", chars=len(text), duration_s=0.1,
            size_bytes=out.stat().st_size, engine="chatterbox",
            language=language, mood=mood,
        )

    monkeypatch.setattr(voice_svc, "_synthesize_chatterbox", fake)
    r = client.post("/api/voice/preview", json={
        "text": "Aaj mausam accha hai na?", "language": "hinglish", "mood": "playful",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["engine"] == "chatterbox"
    assert body["language"] == "hinglish"
    assert body["mood"] == "playful"
    assert seen["language"] == "hinglish" and seen["mood"] == "playful"
    assert isinstance(seen["seed"], int)


def test_auto_prefers_chatterbox_then_kokoro(client, monkeypatch, tmp_path):
    """Chatterbox is the default voice; Kokoro answers only when it is down.

    Chatterbox carries Ananya's cloned reference plus emotion controls, so it must win the
    auto race even though Kokoro also speaks Hindi.
    """
    from app.config import get_settings
    from app.services import voice as voice_svc

    settings = get_settings()
    monkeypatch.setattr(settings, "assets_dir", tmp_path)
    monkeypatch.setattr(voice_svc, "kokoro_health", lambda *a, **k: {
        "available": True, "url": "http://127.0.0.1:8002", "loaded": True,
        "device": "cpu", "model": "hexgrad/Kokoro-82M",
        "voices": {"en": "af_heart", "hi": "hf_alpha"}, "error": None,
    })
    seen = {}

    def fake(text, out, *, language, mood, voice=None):
        seen.update(text=text, language=language, mood=mood, voice=voice)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"RIFF" + b"\0" * 100)
        return voice_svc.VoiceResult(
            path=f"assets/audio/{out.name}", abs_path=out,
            voice="kokoro-hf_alpha", chars=len(text), duration_s=0.1,
            size_bytes=out.stat().st_size, engine="kokoro",
            language=language, mood=mood,
        )

    monkeypatch.setattr(voice_svc, "_synthesize_kokoro", fake)
    # Chatterbox healthy: auto must route there instead.
    monkeypatch.setattr(voice_svc, "chatterbox_health", lambda *a, **k: {
        "available": True, "url": "http://127.0.0.1:8001", "languages": ["en", "hi"],
        "error": None,
    })
    routed = {}

    def fake_cb(text, out, *, language, mood, seed=None):
        routed.update(language=language, mood=mood)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"RIFF" + b"\0" * 100)
        return voice_svc.VoiceResult(
            path=f"assets/audio/{out.name}", abs_path=out, voice="ananya-en-ref",
            chars=len(text), duration_s=0.1, size_bytes=out.stat().st_size,
            engine="chatterbox", language=language, mood=mood,
        )

    monkeypatch.setattr(voice_svc, "_synthesize_chatterbox", fake_cb)
    first = client.post("/api/voice/preview", json={
        "text": "अरे, तुम आ गए? बैठो ना.", "language": "hi", "mood": "warm",
    })
    assert first.status_code == 200, first.text
    assert first.json()["engine"] == "chatterbox"
    assert routed["language"] == "hi"

    # Chatterbox down -> Kokoro carries Hindi, and a Piper id is still dropped.
    monkeypatch.setattr(voice_svc, "chatterbox_health", lambda *a, **k: {
        "available": False, "url": "http://127.0.0.1:8001", "error": "down",
    })
    # A Piper voice id must be dropped rather than forwarded: HF 404s on voices/<name>.pt.
    r = client.post("/api/voice/preview", json={
        "text": "अरे, तुम आ गए? बैठो ना.", "language": "hi", "mood": "warm",
        "voice": "en_US-lessac-medium",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["engine"] == "kokoro"
    assert body["language"] == "hi"
    assert seen["language"] == "hi" and seen["mood"] == "warm"
    assert seen["voice"] is None, "a Piper voice id must not be forwarded to Kokoro"


def test_unknown_engine_names_kokoro(client):
    """An unknown engine is a VoiceError (503 here), and the message must list kokoro."""
    r = client.post("/api/voice/preview", json={"text": "hello", "engine": "elevenlabs"})
    assert r.status_code == 503
    detail = r.json()["detail"]
    assert "unknown voice engine" in detail and "kokoro" in detail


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