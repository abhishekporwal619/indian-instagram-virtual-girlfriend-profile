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

import re
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

from ..config import get_settings

DEFAULT_VOICE = "en_US-lessac-medium"

# Emoji and pictographs: espeak reads them as "robot face" or drops them, which sounds
# broken in a reel. The disclosure emoji is removed from speech; the label stays in the
# caption/pixels, which is where it has to be visible anyway.
_EMOJI = re.compile(
    "[" "\U0001F300-\U0001FAFF" "\U00002600-\U000027BF" "\U0001F1E6-\U0001F1FF"
    "\U0000FE0F" "\U0000200D" "]+"
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WS = re.compile(r"\s+")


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


def synthesize(text: str, out_path: str | Path | None = None, *,
               voice: str | None = None) -> VoiceResult:
    """Render ``text`` to a 22 kHz mono WAV. Raises ``VoiceError`` on any failure."""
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
    )


def _relative_to_content(path: Path) -> str:
    """Return the project-root-relative path the app serves under /assets."""
    try:
        rel = path.resolve().relative_to(Path(_s().assets_dir).resolve().parent)
        return rel.as_posix()
    except ValueError:
        return path.as_posix()