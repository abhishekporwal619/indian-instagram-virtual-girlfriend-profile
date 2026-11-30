"""Kokoro TTS provider for the studio — HTTP contract identical to chatterbox_server.

Why a separate process: Kokoro pins its own torch/misaki/pyworld set, so it runs
from `models/kokoro/.venv` (bootstrap_kokoro.sh) and never touches the app venv.

Contract (mirrored from scripts/chatterbox_server.py):
    GET  /health  -> {"ok", "loaded", "device", "model", "voices", "error"}
    POST /tts     -> audio/wav  (12/24 kHz mono PCM)

Design notes earned from the Chatterbox rounds:
  * "harsh / manly" was 2.5-5 kHz energy plus a loud master. The master chain
    here is *subtractive* at those bands and lands at -16 LUFS (Instagram's
    normalisation point) instead of -20.
  * Warmth is a slow read with soft onsets: default speed 0.94 EN / 0.96 HI and
    clause-level synthesis with real sentence punctuation, uneven pauses.
  * Hindi reads flat from Kokoro: `f0_expand` widens the F0 contour about its
    median with pyworld WORLD analysis (same lever as chatterbox-spike/hi_fix.py).
  * Nothing here is gender-ambiguous by luck: the voice is pinned per language.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

# A globally exported PYTHONPATH (Hermes exports one pointing at its own venv) is applied
# to sys.path by the interpreter *before* this file runs, putting a foreign torch/numpy
# ahead of the ones in models/kokoro/.venv. Drop anything that is not this interpreter's
# own prefix or its base install; stdlib and venv paths both survive.
_PREFIXES = tuple(os.path.normcase(p) for p in (sys.prefix, sys.base_prefix) if p)
sys.path[:] = [p for p in sys.path
               if not p or os.path.normcase(p).startswith(_PREFIXES)]
import tempfile
import threading
import time
import traceback
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "models" / "kokoro" / "hf"
CACHE.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(CACHE))

MAX_CHARS = 1200
SILENCE_S = 0.22

# Voice pins. EN = warm young-adult female; HI = Kokoro's Hindi female voices.
# af_bella: youngest-sounding of the eight auditions that also articulates cleanly
# (median F0 204 Hz, spectral centroid 3102 Hz but only 19.3% of energy in the 2-6 kHz
# presence band, i.e. brighter than af_heart without its bite; WER 0 on the eval line).
# af_sky reads younger still (168 Hz, 1959 Hz centroid) but drops the /h/ in "Hey".
# Auditions: chatterbox-spike/warm_app/gf/{af_*,hf_*}.{wav,mp3} + metrics.json.
VOICE_EN = os.environ.get("STUDIO_KOKORO_VOICE_EN", "af_bella")
VOICE_HI = os.environ.get("STUDIO_KOKORO_VOICE_HI", "hf_alpha")
SPEED_EN = float(os.environ.get("STUDIO_KOKORO_SPEED_EN", "0.94"))
SPEED_HI = float(os.environ.get("STUDIO_KOKORO_SPEED_HI", "0.96"))
F0_EXPAND_HI = float(os.environ.get("STUDIO_KOKORO_F0_HI", "1.25"))

# Warm master chain - subtractive at the harsh bands, no presence boost.
WARM_FILTER = (
    "highpass=f=75,"
    "equalizer=f=220:t=q:w=0.9:g=2.0,"
    "equalizer=f=500:t=q:w=1.0:g=-2.2,"
    "equalizer=f=1800:t=q:w=1.2:g=-0.8,"
    "equalizer=f=3200:t=q:w=1.4:g=1.0,"
    "equalizer=f=7000:t=q:w=1.6:g=-1.2,"
    "deesser=i=0.12,"
    "acompressor=threshold=-22dB:ratio=2.5:attack=15:release=220:makeup=2,"
    "loudnorm=I=-16:TP=-1.5:LRA=11,"
    "alimiter=limit=0.95:level=false"
)

MOODS = {
    # mood -> (speed multiplier, pause scale)
    "neutral": (1.0, 1.0),
    "warm": (0.97, 1.15),
    "soft": (0.95, 1.25),
    "playful": (1.0, 0.85),
    "calm": (0.96, 1.2),
    "excited": (1.03, 0.75),
}

from typing import Any

_PIPELINES: dict[str, Any] = {}
_LOCK = threading.Lock()
_LAST_ERROR = ""


def _lang_code(language_id: str) -> str:
    return "h" if str(language_id).lower().startswith("hi") else "a"


# Kokoro voice ids are <lang><gender>_<name>, e.g. af_heart, hf_alpha. Anything else
# (notably a Piper voice like en_US-lessac-medium) must never reach the loader: HF then
# 404s on voices/<name>.pt and the whole render dies.
VOICE_ID_PREFIX = {"a": ("af_", "am_"), "h": ("hf_", "hm_")}


def _voice_for(language_id: str, voice: str | None) -> str:
    code = _lang_code(language_id)
    default = VOICE_HI if code == "h" else VOICE_EN
    if not voice:
        return default
    voice = str(voice).strip()
    if not voice.startswith(VOICE_ID_PREFIX.get(code, ())) or voice.endswith(".pt"):
        print(f"[kokoro] ignoring incompatible voice {voice!r} for lang {code!r}",
              file=sys.stderr)
        return default
    return voice


def _pipeline(language_id: str) -> Any:
    code = _lang_code(language_id)
    with _LOCK:
        pipe = _PIPELINES.get(code)
        if pipe is None:
            from kokoro import KPipeline

            pipe = KPipeline(lang_code=code, repo_id="hexgrad/Kokoro-82M")
            _PIPELINES[code] = pipe
        return pipe


def _clauses(text: str) -> list[str]:
    """Split on sentence punctuation so each clause gets its own contour."""
    out, buf = [], ""
    for ch in text:
        buf += ch
        if ch in ".!?।\n":
            if buf.strip():
                out.append(buf.strip())
            buf = ""
    if buf.strip():
        out.append(buf.strip())
    return out or [text.strip()]


# Kokoro pads every clause with its own trailing silence (~0.6-0.9 s measured). Appending
# a pause block on top produced 1.3 s of dead air between sentences, which reads as a
# stalled, unnatural gap. Each clause is trimmed first, then exactly one pause is inserted.
# Phrase-level intonation. Each clause gets a small pitch offset so the read steps through the
# sentence instead of sitting on one plateau; a question lifts its final clause. Measured with
# f0 semitone spread (st_sd): a flat line-read sits near 2 st, natural speech 4.5-5.5 st.
CONTOUR = max(0.0, float(os.environ.get("STUDIO_KOKORO_CONTOUR", "1.0")))
CONTOUR_STEPS = (0.9, -0.6, 0.6, -1.2)       # semitones, cycled per clause
CONTOUR_QUESTION = 1.5                        # taller lift on a clause ending in ?
CONTOUR_SPEED_DELTA = 0.025                   # +-2.5% speed so clauses breathe
PAUSE_AFTER = {".": 0.30, "!": 0.34, "?": 0.34, "…": 0.36, "।": 0.32, "\n": 0.30}
PAUSE_DEFAULT = 0.24
# Global dial for every pause (1.0 = conversational). STUDIO_KOKORO_PAUSE=1.2 stretches.
PAUSE_MUL = max(0.0, float(os.environ.get("STUDIO_KOKORO_PAUSE", "1.0")))
LEAD_S = 0.06
TAIL_S = 0.18


def _trim_silence(audio: np.ndarray, sr: int, thresh: float = 0.006,
                  frame_s: float = 0.01, keep_s: float = 0.02) -> np.ndarray:
    """Strip leading/trailing silence so pauses can be placed instead of inherited."""
    n = max(1, int(sr * frame_s))
    if audio.size <= n * 3:
        return audio
    energy = np.sqrt(np.convolve(audio.astype(np.float64) ** 2, np.ones(n) / n, mode="same")[::n])
    loud = np.flatnonzero(energy > thresh)
    if loud.size == 0:
        return audio
    keep = int(sr * keep_s)
    return audio[max(0, loud[0] * n - keep):min(audio.size, (loud[-1] + 1) * n + keep)]


def _write_wav(path: Path, audio: np.ndarray, sr: int = 24000) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(pcm.tobytes())


def _read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as f:
        sr = f.getframerate()
        raw = f.readframes(f.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0, sr


def _expand_f0(audio: np.ndarray, sr: int, k: float) -> np.ndarray:
    """Widen the F0 contour about its median (Hindi flatness fix). No-op on error."""
    if k <= 1.001:
        return audio
    try:
        import pyworld as pw

        x = audio.astype(np.float64)
        f0, t = pw.harvest(x, sr, f0_floor=70, f0_ceil=450, frame_period=5.0)
        sp = pw.cheaptrick(x, f0, t, sr)
        ap = pw.d4c(x, f0, t, sr)
        voiced = f0[f0 > 0]
        if voiced.size < 20:
            return audio
        median = float(np.median(voiced))
        f0n = np.where(f0 > 0, median + (f0 - median) * k, 0.0)
        y = pw.synthesize(f0n, sp, ap, sr)
        return np.asarray(y, dtype=np.float32)
    except Exception as exc:  # noqa: BLE001 - never break synthesis on a post-process
        print(f"[kokoro] f0 expand skipped: {exc}", file=sys.stderr)
        return audio


def _shift_f0(audio: np.ndarray, sr: int, semitones: float) -> np.ndarray:
    """Move one clause's pitch by `semitones`, formants preserved. No-op on error.

    Kokoro renders clause by clause, and every clause came out on the same plateau, which is
    what "reading a line plainly, no ups and downs" describes: no phrase-level contour. Shifting
    whole clauses (rather than widening every syllable, which _expand_f0 already does) is what
    adds the intonation a person speaking to someone has.
    """
    if abs(semitones) < 0.05:
        return audio
    try:
        import pyworld as pw

        x = audio.astype(np.float64)
        f0, t = pw.harvest(x, sr, f0_floor=70, f0_ceil=450, frame_period=5.0)
        if f0[f0 > 0].size < 20:
            return audio
        sp = pw.cheaptrick(x, f0, t, sr)
        ap = pw.d4c(x, f0, t, sr)
        y = pw.synthesize(f0 * (2.0 ** (semitones / 12.0)), sp, ap, sr)
        return np.asarray(y, dtype=np.float32)
    except Exception as exc:  # noqa: BLE001 - never break synthesis on a post-process
        print(f"[kokoro] clause contour skipped: {exc}", file=sys.stderr)
        return audio


def _master(src: Path, dst: Path, sr: int) -> bool:
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
           "-af", WARM_FILTER, "-ar", str(sr), "-ac", "1", str(dst)]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=120).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def synthesize(body: dict) -> Path:
    global _LAST_ERROR
    text = str(body.get("text") or "").strip()
    if not text:
        raise ValueError("empty text")
    if len(text) > MAX_CHARS:
        raise ValueError(f"text too long ({len(text)} > {MAX_CHARS} chars)")
    language_id = str(body.get("language_id") or "en")
    voice = _voice_for(language_id, body.get("voice"))
    mood = str(body.get("mood") or "warm").lower()
    speed_mul, pause_scale = MOODS.get(mood, MOODS["warm"])
    base_speed = SPEED_HI if _lang_code(language_id) == "h" else SPEED_EN
    speed = float(body.get("speed") or base_speed) * speed_mul

    pipe = _pipeline(language_id)
    sr = 24000
    spoken: list[tuple[np.ndarray, float]] = []
    clauses = _clauses(text)
    for idx, clause in enumerate(clauses):
        # Phrase-level contour: a person's pitch steps through a sentence instead of sitting on
        # one plateau. Statements settle downward, a question lifts at the end, and every clause
        # is also nudged in speed so the read has dynamics rather than a metronome.
        pitch_steps = CONTOUR_STEPS[idx % len(CONTOUR_STEPS)]
        if clause[-1:] in {"?", "¿"}:
            pitch_steps = CONTOUR_QUESTION
        clause_speed = speed * (1.0 + CONTOUR_SPEED_DELTA * ((idx % 3) - 1))
        chunk = [np.asarray(a, dtype=np.float32)
                 for _, _, a in pipe(clause, voice=voice, speed=clause_speed)]
        chunk = [_trim_silence(a, sr) for a in chunk if a.size]
        if not chunk:
            continue
        pause = PAUSE_AFTER.get(clause[-1], PAUSE_DEFAULT) * pause_scale * PAUSE_MUL
        joined = np.concatenate(chunk)
        spoken.append((_shift_f0(joined, sr, pitch_steps * CONTOUR), pause))
    if not spoken:
        raise RuntimeError("kokoro produced no audio")
    pieces: list[np.ndarray] = [np.zeros(int(sr * LEAD_S), dtype=np.float32)]
    for i, (a, pause) in enumerate(spoken):
        pieces.append(a)
        pieces.append(np.zeros(int(sr * (TAIL_S if i == len(spoken) - 1 else pause)),
                               dtype=np.float32))
    audio = np.concatenate(pieces)
    if _lang_code(language_id) == "h":
        audio = _expand_f0(audio, sr, F0_EXPAND_HI)

    fd, tmp = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    raw = Path(tmp)
    out = raw.with_name(raw.stem + "-mastered.wav")
    try:
        _write_wav(raw, audio, sr)
        if not _master(raw, out, sr):
            print("[kokoro] master skipped, returning raw", file=sys.stderr)
            out = raw
        return out
    except Exception as exc:  # noqa: BLE001 - surface a bounded reason
        _LAST_ERROR = f"{type(exc).__name__}: {exc}"
        raise


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # quiet access log
        pass

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if self.path.split("?")[0] not in ("/health", "/"):
            self._json(404, {"ok": False, "error": "not found"})
            return
        self._json(200, {
            "ok": True,
            "loaded": bool(_PIPELINES),
            "device": "cpu",
            "model": "hexgrad/Kokoro-82M",
            "voices": {"en": VOICE_EN, "hi": VOICE_HI},
            "error": _LAST_ERROR or None,
        })

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        if self.path.split("?")[0] != "/tts":
            self._json(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            if not isinstance(body, dict):
                raise ValueError("JSON object expected")
        except (ValueError, json.JSONDecodeError):
            self._json(400, {"ok": False, "error": "invalid request body"})
            return
        try:
            out = synthesize(body)
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001
            global _LAST_ERROR
            _LAST_ERROR = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()
            self._json(503, {"ok": False, "error": _LAST_ERROR[:500]})
            return
        try:
            data = out.read_bytes()
        finally:
            out.unlink(missing_ok=True)
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def warm_cache() -> None:
    """Download the model + both voices before the first render asks for them.

    A cold cache inside a freshly started process failed the very first request with a
    confusing 404 from HF ("Entry Not Found for url: .../voices/"), while the same
    download worked standalone. Doing it once at boot removes that first-request race.
    """
    from huggingface_hub import hf_hub_download

    for name in ("config.json", f"voices/{VOICE_EN}.pt", f"voices/{VOICE_HI}.pt"):
        try:
            hf_hub_download(repo_id="hexgrad/Kokoro-82M", filename=name)
        except Exception as exc:  # noqa: BLE001 - offline install: report, do not crash
            print(f"[kokoro] warm {name} failed: {exc}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if "--warm" in args:
        warm_cache()
        print("[kokoro] cache warmed")
        return 0
    port = int(os.environ.get("STUDIO_KOKORO_PORT", "8002"))
    print(f"[kokoro] listening on 127.0.0.1:{port} (en={VOICE_EN}, hi={VOICE_HI})")
    # Warm in the background so /health answers immediately.
    threading.Thread(target=warm_cache, name="kokoro-warm", daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())