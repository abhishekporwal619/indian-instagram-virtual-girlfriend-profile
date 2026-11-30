"""Local text-to-speech for reel voiceover (Phase 3 voice, decision C4-adjacent).

Piper, CPU-only, MIT-licensed, fully offline: ``models/piper/piper.exe`` plus a local
``.onnx`` voice. Nothing is uploaded and no endpoint is called (GUARDRAILS H1). The
service fails CLOSED — a missing binary or voice raises ``VoiceError`` with the bootstrap
command to run, never a silent empty file.

Why a subprocess and not a Python package: the Piper runtime ships the espeak-ng
phonemiser as native data next to the exe, and that pairing is what makes the voice
pronounce Indian-English names acceptably. Spawning it costs ~15 ms of process startup
and keeps the backend's dependency set unchanged.

Known runtime limit: the 2023.11 Piper build aborts with "…is not a single codepoint" on
some newer voices (``en_US-amy-medium`` is one). ``en_US-lessac-medium`` is verified here;
``tts_voice`` defaults to it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path

from ..config import get_settings

DEFAULT_VOICE = "en_US-lessac-medium"

# Expressive engine. Chatterbox's ``exaggeration`` is an intensity dial, not a full
# emotion classifier: the words still carry the feeling, while these presets change how
# far the delivery leans into it and how much it pauses/variates. Keep every value inside
# Chatterbox's documented ranges (exaggeration 0.25–2.0, cfg_weight 0–1, temp 0.05–5).
# Values are audited, not invented: every mood below was rendered 4-7 times on the
# studio reference (models/chatterbox/ref/ananya-en-ref.wav), transcribed, and kept only
# if the register stayed in an adult female band (F0 196-214 Hz) and the words came back
# intact. Exaggeration above ~0.9 smears consonants ("Ananya" transcribed as "a mania"),
# which is why excited sits at 0.88 and serious no longer leans on pure flatness.
# Audited on the studio reference, not guessed: every value below was rendered, then
# transcribed with Whisper and measured until it kept "Ananya" intact and stayed in an
# adult female band (F0 ~200-220 Hz). Two rules came out of that:
#   * exaggeration above ~0.80 smears the unstressed syllable ("Ananya" -> "a mania"),
#     so excited is capped at 0.80;
#   * cfg_weight near 0.35 plus low exaggeration (0.35) flattens articulation the same
#     way, so the floor here is 0.56/0.38.
# Softness itself comes from the server's master chain, not from these numbers - a
# mood should change the acting, not the timbre, and pushing softness through the
# sampler just made every mood sound the same and mushier.
MOOD_PRESETS: dict[str, dict[str, float]] = {
    "neutral":  {"exaggeration": 0.66, "cfg_weight": 0.40, "temperature": 0.72},
    # cfg_weight 0.50 was measured, not guessed: at 0.40 the clone blurs consonants — "Hey
    # baby" transcribed as "Hey Libby" and Hindi सुबह/काश lost their aspiration (whisper
    # WER 0.06 EN / 0.38 HI). At 0.50-0.60 WER drops to 0.00 EN while the emotional contour
    # (5.4 st of pitch movement vs the reference's 5.2) survives.
    "warm":     {"exaggeration": 0.62, "cfg_weight": 0.50, "temperature": 0.65},
    "playful":  {"exaggeration": 0.72, "cfg_weight": 0.40, "temperature": 0.74},
    "excited":  {"exaggeration": 0.80, "cfg_weight": 0.42, "temperature": 0.78},
    "calm":     {"exaggeration": 0.58, "cfg_weight": 0.38, "temperature": 0.68},
    "serious":  {"exaggeration": 0.56, "cfg_weight": 0.40, "temperature": 0.68},
}
LANGUAGES = ("en", "hi", "hinglish")
# Persona defaults follow the voice bibles in content/voices/*.md: Ananya is mostly
# English with a warm teacherly read, Meera is Hinglish and dry/playful, Zoya is
# Hindi/Urdu and unhurried. A caller can always override.
PERSONA_VOICE_DEFAULTS: dict[str, dict[str, str]] = {
    "ananya-iyer":  {"language": "en",       "mood": "warm"},
    "meera-sharma": {"language": "hinglish", "mood": "playful"},
    "zoya-khan":    {"language": "hi",       "mood": "calm"},
}
DEFAULT_PERSONA_VOICE = {"language": "en", "mood": "warm"}

# Emoji and pictographs: espeak reads them as "robot face" or drops them, which sounds
# broken in a reel. The disclosure emoji is removed from speech; the label stays in the
# caption/pixels, which is where it has to be visible anyway.
_EMOJI = re.compile(
    "[" "\U0001F300-\U0001FAFF" "\U00002600-\U000027BF" "\U0001F1E6-\U0001F1FF"
    "\U0000FE0F" "\U0000200D" "]+"
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WS = re.compile(r"\s+")

# Hindi exaggeration is pinned, not offset from the English preset. Two measurements:
# +0.08 over the mood preset (-> 0.86) buys no pitch movement at all (0.45 vs 0.44 st/10 ms
# over four seeds) but measurably darkens the voice — 1250-3200 Hz energy drops to 2.7% of
# the total against 5.1% at 0.70, centroid 667 vs 715 Hz. That darkness is what read as "a
# bad mic". 0.78 is also darker than 0.70 (680 Hz, 3.9%), so the three mood presets do not
# transfer to Hindi in a monotonic way and the setting is pinned to the one that was heard
# and approved.
HI_EXAGGERATION = 0.70
HI_EXAGGERATION_CAP = 0.86
# Hindi also wants a hotter sampler. Four seeds at each setting: temperature 0.65 gave a
# median 0.51 st/10 ms of pitch movement, 0.80 gave 0.57 with a much tighter spread
# (0.52-0.58 vs 0.42-0.60). The preset temperatures were tuned for English; this is a
# floor, so a mood that already asks for more (excited 0.78) keeps it.
HI_TEMPERATURE_FLOOR = 0.80


class VoiceError(RuntimeError):
    """Speech could not be produced. Callers must surface the message verbatim."""


@dataclass(frozen=True)
class VoiceResult:
    path: str            # content-relative, e.g. assets/audio/voiceover-ab12cd34ef.wav
    abs_path: Path
    voice: str
    chars: int
    duration_s: float
    size_bytes: int
    engine: str = "piper"
    language: str = "en"
    mood: str = "neutral"


def _s():
    return get_settings()


def voices_dir() -> Path:
    return Path(_s().tts_voices_dir)


def voice_file(voice: str | None = None) -> Path:
    name = voice or _s().tts_voice or DEFAULT_VOICE
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", name):   # never build a path from input
        raise VoiceError(f"invalid voice id {name!r}")
    return voices_dir() / f"{name}.onnx"


def available_voices() -> list[str]:
    """Voice ids present on disk *with* their config sidecar (Piper needs both)."""
    d = voices_dir()
    if not d.is_dir():
        return []
    out = []
    for f in sorted(d.glob("*.onnx")):
        if f.with_suffix(".onnx.json").is_file() or f.with_name(f.name + ".json").is_file():
            out.append(f.stem)
    return out


def status() -> dict:
    """Everything the UI needs to explain itself when voice is unavailable."""
    s = _s()
    binary = Path(s.tts_bin)
    voice = voice_file()
    voices = available_voices()
    problem = None
    if not s.tts_enabled:
        problem = "text-to-speech is disabled (STUDIO_TTS_ENABLED=false)"
    elif not binary.is_file():
        problem = f"piper not found at {binary} — run scripts/bootstrap_models.sh step [6]"
    elif not voice.is_file():
        problem = f"voice {voice.name} not found — run scripts/bootstrap_models.sh step [6]"
    return {
        "enabled": s.tts_enabled,
        "available": problem is None,
        "binary": str(binary),
        "binary_present": binary.is_file(),
        "voice": voice.stem,
        "voice_present": voice.is_file(),
        "voices": voices,
        "error": problem,
        "engine": "piper (local, CPU-only, offline)",
        "default_engine": s.tts_engine,
        "kokoro": kokoro_health(),
        "kokoro_voices": dict(KOKORO_VOICES),
        "expressive": chatterbox_health(),
        "moods": list(MOOD_PRESETS),
        "languages": list(LANGUAGES),
        "persona_defaults": PERSONA_VOICE_DEFAULTS,
    }


def sanitize_text(text: str, max_chars: int | None = None) -> str:
    """Make text speakable: no control chars, no emoji, one paragraph, bounded length."""
    limit = max_chars or _s().tts_max_chars
    cleaned = _CONTROL.sub(" ", str(text or ""))
    cleaned = _EMOJI.sub(" ", cleaned)
    cleaned = _WS.sub(" ", cleaned).strip()
    if len(cleaned) > limit:
        raise VoiceError(
            f"text is {len(cleaned)} characters; the local voice accepts at most {limit}"
        )
    if not cleaned:
        raise VoiceError("nothing to speak: the text is empty after cleaning")
    return cleaned


def _duration_s(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as w:
            rate = w.getframerate() or 1
            return round(w.getnframes() / float(rate), 3)
    except (wave.Error, OSError, EOFError):
        return 0.0


def mood_preset(mood: str | None) -> dict[str, float]:
    """Return validated Chatterbox prosody values for a mood name."""
    name = (mood or "warm").strip().lower()
    if name not in MOOD_PRESETS:
        raise VoiceError(
            f"unknown mood {name!r}; choose one of {', '.join(MOOD_PRESETS)}"
        )
    return dict(MOOD_PRESETS[name])


def resolve_voice_defaults(persona_slug: str | None, language: str | None,
                           mood: str | None) -> tuple[str, str]:
    """Fill language/mood from the persona bible, then validate both."""
    defaults = PERSONA_VOICE_DEFAULTS.get((persona_slug or "").strip(),
                                          DEFAULT_PERSONA_VOICE)
    lang = (language or defaults["language"]).strip().lower()
    tone = (mood or defaults["mood"]).strip().lower()
    if lang not in LANGUAGES:
        raise VoiceError(f"unknown language {lang!r}; choose one of {', '.join(LANGUAGES)}")
    if tone not in MOOD_PRESETS:
        raise VoiceError(
            f"unknown mood {tone!r}; choose one of {', '.join(MOOD_PRESETS)}"
        )
    return lang, tone


def chatterbox_health(timeout: float = 0.6) -> dict:
    """Probe the loopback expressive-voice service. Never reaches the internet."""
    s = _s()
    url = (s.tts_chatterbox_url or "").rstrip("/")
    if not url:
        return {"available": False, "url": "", "error": "expressive voice is not configured"}
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {
            "available": bool(data.get("ok")),
            "url": url,
            "loaded": bool(data.get("loaded")),
            "device": data.get("device"),
            "model": data.get("model"),
            "error": None,
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {
            "available": False,
            "url": url,
            "loaded": False,
            "error": f"expressive voice service is not running at {url} ({exc})",
        }


# Kokoro (82M) is the default voice. Voice ids are pinned per language because a
# mismatched id silently produces the wrong speaker; hf_* are Kokoro's Hindi voices.
# Mirror of the pins in scripts/kokoro_server.py. The live service is authoritative
# (health["voices"] wins in synthesize()); these values are the unreachable-fallback so
# the UI never advertises a voice the service is not actually using.
KOKORO_VOICES = {
    "en": os.environ.get("STUDIO_KOKORO_VOICE_EN", "af_bella"),
    "hi": os.environ.get("STUDIO_KOKORO_VOICE_HI", "hf_alpha"),
}
# Kokoro has no emotion sampler: a mood is a speed + pause instruction, not an intensity
# dial. Keep this table in step with MOODS in scripts/kokoro_server.py.
KOKORO_MOOD_SPEED = {
    "neutral": 1.00, "warm": 0.97, "playful": 1.00,
    "excited": 1.03, "calm": 0.96, "serious": 0.95,
}
KOKORO_LANGUAGES = ("en", "hi", "hinglish")


def kokoro_health(timeout: float = 0.6) -> dict:
    """Probe the local Kokoro service. Loopback only — never leaves the machine."""
    s = _s()
    url = (getattr(s, "tts_kokoro_url", "") or "").rstrip("/")
    if not url:
        return {"available": False, "url": "", "error": "kokoro voice is not configured"}
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {"available": False, "url": url, "loaded": False,
                "error": f"kokoro voice service is not running at {url} ({exc})"}
    return {
        "available": bool(data.get("ok")),
        "url": url,
        "loaded": bool(data.get("loaded")),
        "device": data.get("device"),
        "model": data.get("model"),
        "voices": data.get("voices") or {},
        "error": data.get("error") or None,
    }


def _kokoro_voice(language: str, voice: str | None) -> str | None:
    """Keep a voice only if it is a Kokoro id usable for this language.

    `voice` usually arrives from the persona's Piper config (e.g. en_US-lessac-medium).
    Forwarding that to Kokoro makes HF 404 on voices/<name>.pt and kills the render, so
    anything that is not <af_|am_|hf_|hm_>_<name> is dropped in favour of the pin.
    """
    if not voice:
        return None
    lang_id = "hi" if language in {"hi", "hinglish"} else "en"
    ok = ("hf_", "hm_") if lang_id == "hi" else ("af_", "am_")
    voice = str(voice).strip()
    return voice if voice.startswith(ok) and not voice.endswith(".pt") else None


def _synthesize_kokoro(text: str, out: Path, *, language: str, mood: str,
                       voice: str | None = None) -> VoiceResult:
    """Render with the local Kokoro service and write its WAV atomically."""
    s = _s()
    health = kokoro_health()
    if not health["available"]:
        raise VoiceError(
            "the Kokoro voice service is not running — start it with "
            "`bash scripts/start_studio.sh restart` (or run scripts/bootstrap_kokoro.sh)"
        )
    lang_id = "hi" if language in {"hi", "hinglish"} else "en"
    voice = _kokoro_voice(language, voice)
    payload = {
        "text": text,
        "language_id": lang_id,
        "mood": mood,
        "speed": KOKORO_MOOD_SPEED.get(mood, 1.0),
    }
    if voice:
        payload["voice"] = voice
    req = urllib.request.Request(
        f"{health['url']}/tts",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=s.tts_kokoro_timeout_s) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise VoiceError(f"kokoro voice failed (HTTP {exc.code}): {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise VoiceError(
            f"kokoro voice timed out after {s.tts_kokoro_timeout_s:.0f}s: {exc}"
        ) from exc

    if len(body) < 44 or body[:4] != b"RIFF":
        raise VoiceError("kokoro returned no playable WAV")
    part = out.with_suffix(out.suffix + ".part")
    part.write_bytes(body)
    part.replace(out)
    if not out.is_file() or out.stat().st_size == 0:
        raise VoiceError("kokoro produced an empty file")
    speaker = voice or (health.get("voices") or {}).get(lang_id) or KOKORO_VOICES[lang_id]
    return VoiceResult(
        path=_relative_to_content(out),
        abs_path=out,
        voice=f"kokoro-{speaker}",
        chars=len(text),
        duration_s=_duration_s(out),
        size_bytes=out.stat().st_size,
        engine="kokoro",
        language=language,
        mood=mood,
    )


def _synthesize_chatterbox(text: str, out: Path, *, language: str, mood: str,
                           seed: int | None = None) -> VoiceResult:
    """Call the local Chatterbox service and write its WAV response atomically."""
    s = _s()
    health = chatterbox_health()
    if not health["available"]:
        raise VoiceError(
            "the expressive voice service is not running — start it with "
            "`bash scripts/start_studio.sh restart` (or run scripts/bootstrap_chatterbox.sh)"
        )
    preset = mood_preset(mood)
    lang_id = "hi" if language in {"hi", "hinglish"} else "en"
    exaggeration = preset["exaggeration"]
    temperature = preset["temperature"]
    if lang_id == "hi":
        exaggeration = min(HI_EXAGGERATION_CAP, HI_EXAGGERATION)
        temperature = max(temperature, HI_TEMPERATURE_FLOOR)
    payload = {
        "text": text,
        "language_id": lang_id,
        "exaggeration": exaggeration,
        "cfg_weight": preset["cfg_weight"],
        "temperature": temperature,
        "seed": seed,
    }
    req = urllib.request.Request(
        f"{health['url']}/tts",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=s.tts_chatterbox_timeout_s) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise VoiceError(f"expressive voice failed (HTTP {exc.code}): {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise VoiceError(
            f"expressive voice timed out after {s.tts_chatterbox_timeout_s:.0f}s: {exc}"
        ) from exc

    if len(body) < 44 or body[:4] != b"RIFF":
        raise VoiceError("expressive voice returned no playable WAV")
    part = out.with_suffix(out.suffix + ".part")
    part.write_bytes(body)
    part.replace(out)
    if not out.is_file() or out.stat().st_size == 0:
        raise VoiceError("expressive voice produced an empty file")
    return VoiceResult(
        path=_relative_to_content(out),
        abs_path=out,
        voice=f"chatterbox-{language}-v2",
        chars=len(text),
        duration_s=_duration_s(out),
        size_bytes=out.stat().st_size,
        engine="chatterbox",
        language=language,
        mood=mood,
    )


def _synthesize_piper(text: str, out_path: str | Path | None = None, *,
                      voice: str | None = None) -> VoiceResult:
    """Render ``text`` with the local Piper binary. Raises ``VoiceError`` on failure."""
    s = _s()
    if not s.tts_enabled:
        raise VoiceError("text-to-speech is disabled (STUDIO_TTS_ENABLED=false)")

    binary = Path(s.tts_bin)
    if not binary.is_file():
        raise VoiceError(
            f"piper not found at {binary} — run scripts/bootstrap_models.sh step [6]"
        )
    model = voice_file(voice)
    if not model.is_file():
        raise VoiceError(
            f"voice {model.name} not found — run scripts/bootstrap_models.sh step [6]"
        )

    spoken = sanitize_text(text)
    if out_path is None:
        # assets/ is what main.py mounts at /assets, so anything written here is
        # playable from the SPA at /assets/audio/<file>.wav.
        audio_dir = Path(s.assets_dir) / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        out_path = audio_dir / "voiceover.wav"
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()

    # cwd must be the Piper dir: it loads espeak-ng.dll and onnxruntime.dll from there.
    try:
        proc = subprocess.run(
            [str(binary), "-m", str(model), "-f", str(out)],
            input=spoken.encode("utf-8"),
            cwd=str(binary.parent),
            capture_output=True,
            timeout=s.tts_timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise VoiceError(f"piper timed out after {s.tts_timeout_s:.0f}s") from exc
    except OSError as exc:
        raise VoiceError(f"could not start piper: {exc}") from exc

    if not out.is_file() or out.stat().st_size == 0:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        tail = " | ".join(err[-3:]) if err else f"exit code {proc.returncode}"
        raise VoiceError(f"piper produced no audio: {tail}")

    return VoiceResult(
        path=_relative_to_content(out),
        abs_path=out,
        voice=model.stem,
        chars=len(spoken),
        duration_s=_duration_s(out),
        size_bytes=out.stat().st_size,
        engine="piper",
        language="en",
        mood="neutral",
    )


def synthesize(text: str, out_path: str | Path | None = None, *,
               voice: str | None = None, engine: str | None = None,
               language: str | None = None, mood: str | None = None,
               seed: int | None = None) -> VoiceResult:
    """Render speech locally, preferring the expressive engine when asked.

    ``engine="auto"`` prefers Chatterbox (Ananya's cloned voice, with emotion and CFG
    controls), falls back to Kokoro, then to Piper for English. Hindi/Hinglish never
    silently fall back to an English Piper voice: that would be unintelligible, so it
    fails with an actionable message instead.
    """
    s = _s()
    if not s.tts_enabled:
        raise VoiceError("text-to-speech is disabled (STUDIO_TTS_ENABLED=false)")
    spoken = sanitize_text(text)
    lang, tone = resolve_voice_defaults(None, language, mood)
    chosen = (engine or getattr(s, "tts_engine", "auto") or "auto").strip().lower()
    if chosen not in {"auto", "piper", "chatterbox", "kokoro"}:
        raise VoiceError(
            f"unknown voice engine {chosen!r}; choose auto, kokoro, chatterbox or piper"
        )

    if chosen == "auto":
        # Chatterbox first: it renders through Ananya's cloned reference (EN + HI) and
        # exposes exaggeration/cfg_weight, which is what carries the emotional contour a
        # girlfriend voice needs. Kokoro is the CPU fallback — its Hindi is flat and its
        # English reads bright/thin against the reference timbre. Piper is last.
        if chatterbox_health()["available"]:
            chosen = "chatterbox"
        elif kokoro_health()["available"]:
            chosen = "kokoro"
        elif lang == "en":
            chosen = "piper"
        else:
            raise VoiceError(
                f"{lang} voice needs a local expressive engine, and neither is running — "
                "start it with `bash scripts/start_studio.sh restart` "
                "(or run scripts/bootstrap_kokoro.sh)"
            )

    if chosen == "piper" and lang != "en":
        raise VoiceError(
            f"the Piper voice is English-only; {lang} needs the expressive engine"
        )

    if out_path is None:
        audio_dir = Path(s.assets_dir) / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        out_path = audio_dir / "voiceover.wav"
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    if chosen == "kokoro":
        return _synthesize_kokoro(
            spoken, out, language=lang, mood=tone, voice=_kokoro_voice(lang, voice)
        )
    if chosen == "chatterbox":
        stable_seed = seed
        if stable_seed is None:
            stable_seed = int(hashlib.sha1(
                f"{spoken}|{lang}|{tone}".encode("utf-8")
            ).hexdigest()[:8], 16)
        return _synthesize_chatterbox(spoken, out, language=lang, mood=tone,
                                      seed=stable_seed)
    return _synthesize_piper(spoken, out, voice=voice)


def _relative_to_content(path: Path) -> str:
    """Return the project-root-relative path the app serves under /assets."""
    try:
        rel = path.resolve().relative_to(Path(_s().assets_dir).resolve().parent)
        return rel.as_posix()
    except ValueError:
        return path.as_posix()