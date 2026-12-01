#!/usr/bin/env python
"""Loopback-only IndicF5 Hindi TTS service for the studio.

Why a separate process: IndicF5 (ai4bharat) needs its own torch stack plus the
*ai4bharat fork* of ``f5_tts``, and a ~1.4 GB checkpoint. Keeping it out of the
FastAPI backend means the backend's dependency set (and its test suite) stay
small, and a CUDA OOM here cannot take the approval queue down.

It is deliberately Hindi-only. IndicF5's English is not usable: a pure-English
line transcribes as nonsense even when the Hindi lines come back word-exact, and
English loanwords inside Hinglish (``virtual girlfriend``, ``coffee``) turn into
Indic syllables. English and Hinglish therefore stay on Chatterbox, and this
service refuses anything but ``language_id="hi"`` so a caller cannot silently get
a mangled Hinglish take.

HARD REQUIREMENT — the f5_tts import must resolve to the ai4bharat fork
(``<INDICF5_HOME>/indicf5_repo/f5_tts``), never the PyPI ``f5-tts`` 1.2.x. 1.2.x
defaults to the EPSS sampler, passes ``cache=True`` into the DiT forward and
changed the duration/lens clamping; against an IndicF5 checkpoint that yields
fluent-sounding babble (Whisper WER ~1.0) with a perfectly healthy reference and
text-token path. ``load_indicf5_base`` performs that redirect — do not import
``f5_tts`` before it.

Endpoints
    GET  /health  -> {"ok", "loaded", "device", "model", "sr", "ref", "error", ...}
    POST /tts     -> audio/wav; body {"text", "language_id", "speed", "seed", "nfe_step"}

Local-only by construction: binds 127.0.0.1 and never calls an external API at
runtime. Weights and the fork are fetched once by ``scripts/bootstrap_indicf5.sh``.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]

# The IndicF5 stack (fork + weights + loader) can live outside the project: it is
# shared with the audition workbench. Point STUDIO_INDICF5_HOME at it.
INDICF5_HOME = Path(os.environ.get("STUDIO_INDICF5_HOME", r"C:/HERMES/chatterbox-spike/f5"))
WEIGHTS = INDICF5_HOME / "weights" / "indicf5-orig.safetensors"
FORK = INDICF5_HOME / "indicf5_repo" / "f5_tts"
VOCAB = INDICF5_HOME / "vocab.txt"

# Reference timbre — FINAL (owner sign-off 2026-11-30: "only t1 sounds good").
# Do not re-audition references or re-tune nfe_step/cfg_strength/speed/sway without
# the owner listening again; the approved render is
# workspace/voice_samples/indicf5-uzc-voice-T1.wav and every live take is the same
# voice with per-line seed variation. Decision record: docs/VOICE_FINAL_INDICF5.md.
#
# The owner audited the reference variants by ear and accepted
# exactly one: the clip cut from the YouTube reel in samples/user_urls/u-zcAQpe3fk.wav
# (6.95 s, normalised to -20 dBFS, 22050 mono). Its transcript sits beside it and
# MUST stay byte-identical to what the clip says — a mismatched ref_text is what
# produces babble, not the weights.
#
# The previous synthetic reference (models/chatterbox/ref/ananya-hi-ref-v2.wav,
# F0 ~218 Hz, shared with Chatterbox so both engines were the same woman) is kept
# on disk for rollback: STUDIO_INDICF5_REF / STUDIO_INDICF5_REF_TEXT override these.
REF_HI = Path(
    os.environ.get(
        "STUDIO_INDICF5_REF", str(ROOT / "models" / "indicf5" / "ref" / "uzc-hi-ref.wav")
    )
)
_REF_TXT_FILE = REF_HI.with_suffix(".txt")
REF_TXT = os.environ.get("STUDIO_INDICF5_REF_TEXT") or (
    _REF_TXT_FILE.read_text(encoding="utf-8").strip()
    if _REF_TXT_FILE.exists()
    else (
        "अरे तुम आ गए, मैं तो सोच ही रही थी कि आज तुम्हें क्या बताऊं, "
        "तुम्हारे बिना दिन बहुत लंबा लगता है, सच में."
    )
)

MAX_CHARS = 1200
CHUNK_CHARS = 220
SILENCE_S = 0.16

# The one verified generation config (see skill `indicf5-reference-audition`).
# nfe 48 / cfg 2.0 / speed 0.92 / sway -1 renders ~5.9 s for one conversational
# line and transcribes word-exact; every other combination that was measured
# either smeared consonants or came back as babble. Do not "tune" these here.
DEFAULT_NFE = 48
DEFAULT_CFG = 2.0
DEFAULT_SPEED = 0.92
DEFAULT_SWAY = -1.0

_model = None
_vocoder = None
_device = None
_sr = 24000
_lock = threading.Lock()
_last_error: str | None = None


def _backend():
    """Import the IndicF5 loader, which also pins the f5_tts import to the fork."""
    if str(INDICF5_HOME) not in sys.path:
        sys.path.insert(0, str(INDICF5_HOME))
    import load_indicf5_base as backend  # noqa: PLC0415 - deliberate late import
    return backend


def weights_ready() -> tuple[bool, str | None]:
    missing = [str(p) for p in (WEIGHTS, VOCAB, FORK, REF_HI) if not p.exists()]
    if missing:
        return False, (
            f"IndicF5 assets missing: {', '.join(missing)} — run "
            "scripts/bootstrap_indicf5.sh"
        )
    return True, None


def _debug_paths() -> dict:
    """Which interpreter and weights this process actually resolved.

    IndicF5 has twice been destabilised by a shadowed module (PyPI f5-tts instead of
    the ai4bharat fork, a different torch), and that shows up only as collapsed
    durations — never as an import error. Reporting the resolved paths is the cheapest
    way to see it.
    """
    import torch

    info = {"python": sys.executable, "torch": torch.__version__,
            "torch_file": str(getattr(torch, "__file__", "")), "weights": str(WEIGHTS)}
    try:
        import f5_tts

        info["f5_tts"] = str(getattr(f5_tts, "__file__", ""))
        info["f5_tts_path"] = [str(x) for x in getattr(f5_tts, "__path__", [])]
    except Exception as exc:  # pragma: no cover - diagnostic only
        info["f5_tts"] = f"import failed: {exc}"
    return info


def _load():
    global _model, _vocoder, _device, _sr, _last_error
    if _model is not None:
        return _model
    with _lock:
        if _model is not None:
            return _model
        ok, problem = weights_ready()
        if not ok:
            raise RuntimeError(problem)
        backend = _backend()
        started = time.time()
        _model, _vocoder, _device, _vs = backend.build(weights=str(WEIGHTS))
        _sr = 24000
        _last_error = None
        print(
            f"[indicf5] loaded on {_device} in {time.time() - started:.1f}s "
            f"(sr={_sr}, vocab={_vs})",
            flush=True,
        )
        return _model


def _split(text: str) -> list[str]:
    """Split at sentence boundaries so no chunk exceeds the model's window."""
    text = re.sub(r"[*_#>`]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= CHUNK_CHARS:
        return [text]
    parts = re.split(r"(?<=[.!?।;:])\s+", text)
    chunks: list[str] = []
    current = ""
    for part in parts:
        if not part:
            continue
        if len(part) > CHUNK_CHARS:
            for word in part.split():
                if len(current) + len(word) + 1 > CHUNK_CHARS and current:
                    chunks.append(current.strip())
                    current = word
                else:
                    current = f"{current} {word}".strip()
            continue
        if len(current) + len(part) + 1 > CHUNK_CHARS and current:
            chunks.append(current.strip())
            current = part
        else:
            current = f"{current} {part}".strip()
    if current:
        chunks.append(current.strip())
    return chunks or [text]


def synthesize(body: dict) -> bytes:
    import torch

    text = str(body.get("text") or "").strip()
    if not text:
        raise ValueError("text is required")
    if len(text) > MAX_CHARS:
        raise ValueError(
            f"text is {len(text)} characters; the service accepts at most {MAX_CHARS}"
        )
    language_id = str(body.get("language_id") or "hi").lower()
    if language_id != "hi":
        raise ValueError(
            "indicf5 is Hindi-only (language_id must be 'hi'); English and Hinglish "
            "must go to the Chatterbox engine"
        )
    try:
        nfe_step = int(body.get("nfe_step", DEFAULT_NFE))
        speed = float(body.get("speed", DEFAULT_SPEED))
        cfg_strength = float(body.get("cfg_strength", DEFAULT_CFG))
        sway = float(body.get("sway", DEFAULT_SWAY))
        seed = body.get("seed")
        seed = int(seed) if seed is not None else None
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid generation value: {exc}") from exc
    if not 8 <= nfe_step <= 128:
        raise ValueError("nfe_step must be between 8 and 128")
    if not 0.5 <= speed <= 1.5:
        raise ValueError("speed must be between 0.5 and 1.5")

    from chatterbox_server import _master

    model = _load()
    backend = _backend()
    guard = torch.manual_seed(seed) if seed is not None else None  # noqa: F841
    if seed is not None and torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)

    pieces: list[np.ndarray] = []
    for chunk in _split(text):
        audio, sr = backend.infer(
            model, _vocoder, _device, chunk, str(REF_HI), REF_TXT,
            nfe_step=nfe_step, cfg_strength=cfg_strength, speed=speed, sway=sway,
        )
        a = np.asarray(audio, dtype=np.float32).squeeze()
        if a.ndim > 1:
            a = a.mean(axis=0)
        # IndicF5's float range is not guaranteed to be ±1; normalise per take so a
        # loud chunk cannot dominate the concatenation.
        peak = float(np.abs(a).max()) if a.size else 0.0
        if peak > 1e-6:
            a = a * (0.89 / peak)
        pieces.append(a)
        if sr != _sr:
            print(f"[indicf5] WARNING render sr={sr}, expected {_sr}", flush=True)

    if not pieces:
        raise ValueError("nothing to speak: the text is empty after cleaning")
    gap = np.zeros(int(_sr * SILENCE_S), dtype=np.float32)
    joined = np.concatenate([p for pair in zip(pieces, [gap] * len(pieces)) for p in pair][:-1])
    print(
        f"[indicf5] {len(text)} chars md5={hashlib.md5(text.encode('utf-8')).hexdigest()[:12]} "
        f"-> {len(pieces)} chunk(s), {sum(len(p) for p in pieces) / _sr:.2f}s raw",
        flush=True,
    )

    buf = io.BytesIO()
    _write_wav(buf, joined, _sr)
    return _master(buf.getvalue(), text, "hi")


def _write_wav(buf: io.BytesIO, samples: np.ndarray, sr: int) -> None:
    """PCM 16-bit mono, matching the Piper/Chatterbox contract."""
    pcm = np.clip(samples, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype("<i2")
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


class Server(HTTPServer):
    # Single-threaded on purpose. A threading server runs every request in a fresh
    # thread, and reusing the same CUDA-resident model across those threads collapsed
    # the duration predictor after the first render (6.36 s → 2.54 s of babble) even
    # though the identical calls in one thread were byte-stable. One GPU, one model,
    # one request at a time is also what we actually want: renders are serialised anyway.
    allow_reuse_address = False


class Handler(BaseHTTPRequestHandler):
    server_version = "StudioIndicF5/1.0"

    def log_message(self, fmt, *args):  # noqa: A003 - stdlib signature
        print(f"[indicf5] {self.address_string()} {fmt % args}", flush=True)

    def _json(self, status: int, payload: dict):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 - stdlib signature
        if self.path != "/health":
            self._json(404, {"ok": False, "error": "not found"})
            return
        ready, problem = weights_ready()
        self._json(200, {
            "ok": ready,
            "loaded": _model is not None,
            "device": _device,
            "model": "IndicF5 (ai4bharat) + f5_tts fork",
            "sr": _sr,
            "ref": str(REF_HI) if REF_HI.is_file() else None,
            "ref_text": REF_TXT,
            "debug": _debug_paths(),
            "config": {"nfe_step": DEFAULT_NFE, "cfg_strength": DEFAULT_CFG,
                       "speed": DEFAULT_SPEED, "sway": DEFAULT_SWAY},
            "languages": ["hi"],
            "weights": str(WEIGHTS),
            "home": str(INDICF5_HOME),
            "error": problem or _last_error,
        })

    def do_POST(self):  # noqa: N802 - stdlib signature
        if self.path != "/tts":
            self._json(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 64_000:
                raise ValueError("invalid request body")
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("JSON object expected")
            audio = synthesize(body)
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001 - model/GPU failure, bounded reason
            global _last_error
            _last_error = f"{type(exc).__name__}: {exc}"[:500]
            print(f"[indicf5] generation failed: {_last_error}", flush=True)
            self._json(503, {"ok": False, "error": _last_error})
            return
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(audio)))
        self.end_headers()
        self.wfile.write(audio)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int,
                        default=int(os.getenv("STUDIO_INDICF5_PORT", "8003")))
    args = parser.parse_args()
    ready, problem = weights_ready()
    print(f"[indicf5] weights={'ok' if ready else 'missing'} {problem or ''}", flush=True)
    httpd = Server(("127.0.0.1", args.port), Handler)
    print(f"[indicf5] listening on http://127.0.0.1:{args.port} (lazy model load)",
          flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()