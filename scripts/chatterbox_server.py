#!/usr/bin/env python
"""Loopback-only Chatterbox multilingual TTS service for the studio.

Why a separate process: Chatterbox pins torch/transformers/diffusers and loads a ~3 GB
multilingual checkpoint. Keeping it out of the FastAPI backend means the backend's
dependency set (and its tests) stay small, and a GPU OOM here cannot take the approval
queue down. The model is loaded lazily on the first request, so the service is healthy
(and visible in ``/api/voice/status``) before it occupies VRAM.

Endpoints
    GET  /health  -> {"ok", "loaded", "device", "model", "sr", "languages"}
    POST /tts     -> audio/wav; body {"text", "language_id", "exaggeration",
                                      "cfg_weight", "temperature", "seed"}

Local-only by construction: binds 127.0.0.1 and never calls an external API at runtime.
The model is downloaded once by ``scripts/bootstrap_chatterbox.sh`` into
``models/chatterbox/weights`` and loaded from disk with ``from_local``.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = ROOT / "models" / "chatterbox" / "weights"
os.environ.setdefault("HF_HOME", str(ROOT / "models" / "chatterbox" / "hf"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

REQUIRED = (
    "ve.pt",
    "t3_mtl23ls_v2.safetensors",
    "s3gen.pt",
    "grapheme_mtl_merged_expanded_v1.json",
    "conds.pt",
    "Cangjie5_TC.json",
)
MAX_CHARS = 1200
CHUNK_CHARS = 280
SILENCE_S = 0.16

# Reference timbre. Chatterbox without audio_prompt_path falls back to its default
# speaker conditionals, which read male — that is why the app's voiceover sounded like
# a man no matter what exaggeration was set. Both clips here are synthetic voices (never
# a real person), pitch-shifted with formants preserved so F0 sits at an adult ~200 Hz
# while the vocal-tract envelope stays female.
#
# Why two clips: a Hindi-trained reference speaking English slurs the name ("Ananya" ->
# "Anya", 0/12 takes kept it), so English conditions on the English reference and Hindi
# on the Hindi one. Each is a *calm* read, not a projected one — the previous reference
# was an expressive/projected clip, and Chatterbox copied that effort level, which is
# what made every take sound loud and "in your face" rather than intimate.
REF_EN = ROOT / "models" / "chatterbox" / "ref" / "ananya-en-ref.wav"
# v2 (2026-11-30): the old Hindi reference sat at F0 198 Hz / centroid 695 Hz and its
# 5th-percentile pitch was 128 Hz — Chatterbox copied that and read chesty/male-ish.
# v2 is built from an official female prompt rendering: F0 218 Hz, centroid 1057 Hz,
# pitch reaching 453 Hz, and silence-trimmed with 8 ms fades (the untrimmed take made
# Chatterbox warn "reference mel length is not equal to 2 * reference token length",
# meaning the conditionals were being built from a mis-tokenised clip).
REF_HI = ROOT / "models" / "chatterbox" / "ref" / "ananya-hi-ref-v2.wav"
REF_BY_LANG = {"en": REF_EN, "hi": REF_HI}

# The master is matched to a measured reference rather than tuned by proxy.
# NVIDIA Broadcast's Studio Voice is trained to turn a laptop mic into a studio signal,
# so its output on OUR take is a direct measurement of what our take is missing. Its
# deltas, as share of total energy, were:
#   400-800 Hz  -13.9 pp   the "speaking in a drum" body - it was 46% of all energy
#   80-200 Hz    +7.5 pp   chest weight we had stripped out
#   1.6-3 kHz    +4.1 pp   the "cheap speaker" hole: we had 4% where a studio signal
#   3-5 kHz      4.5x      puts 8-13%, and the previous chain CUT 5-7 kHz
# So the earlier 300 Hz tuck was one band too low, and the 5/7 kHz cuts meant to
# de-harsh were removing the clarity the ear needed. Both are gone. The boosts below
# reproduce Broadcast's curve to a ~2 pp band RMS error on both languages, while the
# level is held at -20 LUFS (Broadcast masters near -16) because this is an ASMR read.
# Per-language gains, because the two voices have different deficits: Hindi needs +3.2 dB
# at 250 Hz and +5.6 at 2.5 kHz (its raw take is thinner there) but -4.4 dB at 8 kHz,
# since Devanagari sibilants are sharper than English ones. One shared curve made Hindi
# measurably over-bright (centroid 808 Hz, 9.5% of energy in 2-6 kHz against a ~5%
# target). Each row below is the converged EQ from matching that language's own take to
# Broadcast's Studio Voice output; band RMS error 2.1 pp (en) / 1.9 pp (hi).
POST_GAINS: dict[str, list[tuple[int, float]]] = {
    "en": [(160, 2.0), (250, 1.0), (400, -1.0), (630, -0.4), (1000, -1.2),
           (1600, 1.2), (2500, 4.2), (4000, 3.9), (6300, 2.1), (8000, -2.1)],
    "hi": [(160, 1.7), (250, 3.2), (400, -1.5), (630, -0.9), (1000, 0.3),
           (1600, 1.7), (2500, 5.6), (4000, 2.8), (6300, -0.5), (8000, -4.4)],
}


# The Broadcast-match curve above makes a take sound like a podcast host: it lifts 2.5-4 kHz
# by 4 dB because a phone-mic caller needs clarity. A girlfriend read needs the opposite —
# close, dark, chesty. The reference takes (models/chatterbox/ref/*.wav) measure a spectral
# centroid of 1747-1800 Hz with 5.0-5.4% of energy above 7 kHz; the raw Chatterbox render
# sits at 2250-2450 Hz with ~19% up there, which is exactly the "thin and digital" the ear
# rejects. These two chains were grid-searched against the reference targets
# (centroid 1800 Hz, 20% in 2-6 kHz, 5% above 7 kHz): EN needs a 4.5 kHz shelf because its
# raw take is brighter; HI only needs 6 kHz. Both keep a 19 ms / 5% early reflection for the
# "she is in the room" cue instead of adding reverb tail.
_INTIMATE_BODY = ("asoftclip=type=tanh:threshold=0.7,"
                  "acompressor=threshold=-19dB:ratio=2:attack=10:release=200:makeup=1.5,"
                  "aecho=0.88:0.85:19:0.05,alimiter=limit=0.95")
INTIMATE_CHAINS: dict[str, str] = {
    "en": ("highpass=f=70,highshelf=f=4500:g=-6.0:t=q,"
           "equalizer=f=3400:width_type=o:width=1.7:g=-0.5,"
           "equalizer=f=280:width_type=o:width=1.4:g=1.0," + _INTIMATE_BODY),
    # Hindi needs a presence LIFT, not a cut: aspirated consonants (सुबह, काश) live in the
    # 2-5 kHz friction band, and cutting there is what made an earlier Hindi take sound
    # muffled and slurred.
    #
    # 2026-11-30 (second pass): the previous rewrite cut the top, halved the 280 Hz body and
    # dropped the early reflection, and the owner's verdict was "sounds like someone speaking
    # in a bad mic". Measured, the delivered file had lost the whole presence shelf:
    # 1250-3200 Hz fell to 2.7% of energy against 9.4% on the take that was approved, 800-1250
    # fell to 16% against 31%, crest factor dropped 19.9 -> 14.6 dB and the peak sat 5 dB
    # lower. That is the textbook signature of a laptop mic: no presence, squashed, quiet.
    #
    # This chain is not a guess. The approved take's 11-band energy profile was used as the
    # target and a 144-point grid over six gains was scored against it on three raw takes of
    # the same line; the winner reproduces the profile within 0.7 points per band
    # (1250-3200: 4.0% vs 4.6% target, 800-1250: 29.1% vs 31.2%, 280-800: 53.3% vs 54.2%).
    # The 430 Hz cut is the surprising part — the new reference carries so much low-mid that
    # the 280-800 band was 26 points overweight and drowning the intelligibility range.
    # Body/dynamics/reflection come back through _INTIMATE_BODY, unchanged from the approved
    # setting, because that is what the ear signed off on.
    "hi": ("highpass=f=70,deesser=i=0.15,"
           "equalizer=f=430:width_type=o:width=1.1:g=-5.0,"
           "equalizer=f=280:width_type=o:width=1.4:g=-1.0,"
           "equalizer=f=1000:width_type=o:width=1.3:g=4.0,"
           "equalizer=f=1500:width_type=o:width=0.9:g=1.5,"
           "equalizer=f=2600:width_type=o:width=1.0:g=2.0,"
           "highshelf=f=6500:g=-1.0:t=q,"
           # No compressor on Hindi. _INTIMATE_BODY's 2:1 stage above -19 dB drops the crest
           # factor to 13.5 dB; the approved take measures 19.9 dB, i.e. essentially
           # uncompressed speech. Squashing is exactly what makes a close voice sound like a
           # phone mic. The soft clip and the 19 ms reflection stay: they were in the approved
           # path and the reflection is what makes her sound near the listener.
           "asoftclip=type=tanh:threshold=0.88,aecho=0.88:0.85:19:0.05,"
           # The approved take measured rms -20.0 / peak 0.0 / crest 19.9 dB. Without a
           # loudnorm stage the EQ alone leaves the file 3.5 dB quiet with a squashed crest —
           # quieter-and-flatter is heard as "cheap mic" even when the spectrum is right.
           # Same tail as the English chain.
           "loudnorm=I=-20:TP=-3:LRA=15,alimiter=limit=0.95:level=false"),
}
# "intimate" = the girlfriend voice; "broadcast" = the older host-bright match, kept so the
# two can be A/B'd without a code edit.
MASTER = (os.environ.get("STUDIO_MASTER", "intimate") or "intimate").strip().lower()


def _post_filter(language_id: str) -> str:
    """Master chain for one language: matched EQ, gentle de-ess, intimate loudness."""
    if MASTER in {"off", "none", "raw"}:
        # Bypass the master chain entirely (A/B against the untouched render).
        return "anull"
    if MASTER == "intimate":
        return INTIMATE_CHAINS.get(language_id, INTIMATE_CHAINS["en"])
    bands = POST_GAINS.get(language_id, POST_GAINS["en"])
    eq = ",".join(f"equalizer=f={c}:t=q:w=1.15:g={g:+.1f}" for c, g in bands)
    return ("highpass=f=60," + eq +
            ",deesser=i=0.15,loudnorm=I=-20:TP=-3:LRA=15,alimiter=limit=0.95:level=false")
# Formant-preserved pitch trim. A single fixed factor is not enough: the same reference
# produced takes from 200 to 260 Hz depending on seed, so a fixed 0.95 still let an
# occasional take read like a teenager. TARGET_F0 is the register the voice is cast in;
# each take's own F0 is estimated first and the factor is derived from it, clamped so a
# bad estimate can never shift the voice into the male register.
PITCH = 0.95
# Per-language target: English was cast at 208 Hz; the Hindi reference and every Hindi
# take that survived review measure 224-261 Hz (median ~250), so forcing Hindi down to
# 208 Hz is what made it read chesty. Keep Hindi at its own measured register.
TARGET_F0 = {"en": 208.0, "hi": 250.0}
PITCH_BOUNDS = (0.90, 1.05)

# Characters per second the delivery should land on; used to pull rushed takes back.
TARGET_CPS = {"en": 14.5, "hi": 12.5}
# How many takes to render for Hindi before keeping the best (see _prosody_score). Three is
# the point where the score stops improving in practice; each extra take costs ~1.5 s.
BEST_OF_HI = 5

_model = None
_model_lock = threading.Lock()
_device = None
_sr = 24000
_last_error: str | None = None


def weights_ready() -> tuple[bool, str | None]:
    missing = [name for name in REQUIRED if not (WEIGHTS / name).is_file()]
    if missing:
        return False, (
            f"model weights missing under {WEIGHTS}: {', '.join(missing)} — "
            "run scripts/bootstrap_chatterbox.sh"
        )
    return True, None


def _load():
    global _model, _device, _sr, _last_error
    if _model is not None:
        return _model
    with _model_lock:
        if _model is not None:
            return _model
        ok, problem = weights_ready()
        if not ok:
            raise RuntimeError(problem)
        import torch
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        _device = "cuda" if torch.cuda.is_available() else "cpu"
        started = time.time()
        # from_local(ckpt_dir, device) is the whole signature in chatterbox 0.1.7 —
        # it hardcodes t3_mtl23ls_v2.safetensors, so REQUIRED must match that name.
        _model = ChatterboxMultilingualTTS.from_local(WEIGHTS, _device)
        _sr = int(_model.sr)
        _last_error = None
        print(
            f"[tts] loaded Chatterbox multilingual (t3_mtl23ls_v2) on {_device} in "
            f"{time.time() - started:.1f}s (sr={_sr})",
            flush=True,
        )
        return _model


def _split(text: str) -> list[str]:
    """Split long scripts at sentence boundaries so no chunk exceeds the model window."""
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
            # A single enormous sentence: hard-wrap on spaces rather than truncate.
            words = part.split()
            for word in words:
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
    import torchaudio as ta

    text = str(body.get("text") or "").strip()
    if not text:
        raise ValueError("text is required")
    if len(text) > MAX_CHARS:
        raise ValueError(f"text is {len(text)} characters; the service accepts at most {MAX_CHARS}")
    language_id = str(body.get("language_id") or "en").lower()
    if language_id not in {"en", "hi"}:
        raise ValueError("language_id must be 'en' or 'hi'")
    try:
        exaggeration = float(body.get("exaggeration", 0.5))
        cfg_weight = float(body.get("cfg_weight", 0.5))
        temperature = float(body.get("temperature", 0.8))
        seed = body.get("seed")
        seed = int(seed) if seed is not None else None
        best_of = int(body.get("best_of", BEST_OF_HI))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid prosody value: {exc}") from exc
    if not 0.25 <= exaggeration <= 2.0:
        raise ValueError("exaggeration must be between 0.25 and 2.0")
    if not 0.0 <= cfg_weight <= 1.0:
        raise ValueError("cfg_weight must be between 0.0 and 1.0")
    if not 0.05 <= temperature <= 5.0:
        raise ValueError("temperature must be between 0.05 and 5.0")

    model = _load()
    if seed is not None:
        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)

    ref = REF_BY_LANG.get(language_id, REF_EN)
    prompt = ref if ref.is_file() else None
    if prompt is None:
        print(f"[tts] WARNING reference missing at {ref}; falling back to the model "
              f"default speaker, which reads male", flush=True)

    chunks = _split(text)

    def _render_chunks() -> "torch.Tensor":
        pieces = []
        for chunk in chunks:
            wav = model.generate(
                chunk,
                language_id=language_id,
                exaggeration=exaggeration,
                cfg_weight=cfg_weight,
                temperature=temperature,
                audio_prompt_path=str(prompt) if prompt else None,
            )
            if wav.ndim == 1:
                wav = wav.unsqueeze(0)
            pieces.append(wav.detach().cpu())
        if len(pieces) == 1:
            return pieces[0]
        gap = torch.zeros((1, int(_sr * SILENCE_S)), dtype=pieces[0].dtype)
        return torch.cat([piece for pair in zip(pieces, [gap] * len(pieces)) for piece in pair][:-1], dim=-1)

    joined = _render_chunks()

    # Sampling variance dominates the master chain: two takes of the same Hindi line at the
    # same settings differed by 0.10 in pitch movement and 180 Hz in centroid, while the
    # whole ffmpeg chain only costs 0.08 / 42 Hz. Since the delivery that was signed off on
    # has to be reproduced on every render, render a few takes of a single-chunk script and
    # keep the liveliest one that still lands in the approved brightness band.
    if language_id == "hi" and len(chunks) == 1 and best_of > 1:
        base = seed if seed is not None else 1234
        target_dur = len(re.sub(r"\s+", " ", text).strip()) / TARGET_CPS["hi"]
        target_f0 = TARGET_F0["hi"]
        first = _prosody(joined, _sr)
        best, best_tag, best_score = joined, first, _prosody_score(first, target_dur, target_f0)
        for k in range(1, best_of):
            torch.manual_seed(base + 17 * k)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(base + 17 * k)
            cand = _render_chunks()
            tag = _prosody(cand, _sr)
            score = _prosody_score(tag, target_dur, target_f0)
            print(f"[tts] candidate {k}: {tag['dur']:.2f}s {tag['move']:.2f} st/10ms "
                  f"cent={tag['cent']:.0f} f0={tag['f0']:.0f} score={score:.3f}", flush=True)
            if score > best_score:
                best, best_tag, best_score = cand, tag, score
        print(f"[tts] chose take {best_tag['dur']:.2f}s {best_tag['move']:.2f} st/10ms "
              f"cent={best_tag['cent']:.0f} f0={best_tag['f0']:.0f} "
              f"(target {target_dur:.2f}s / {target_f0:.0f} Hz)", flush=True)
        joined = best
    buf = io.BytesIO()
    # pcm_s16le to match the Piper path and the RUNBOOK contract; torchaudio's wav
    # default for a float tensor is 32-bit float, which doubles the file and makes
    # downstream ffmpeg muxing needlessly fussy.
    ta.save(buf, joined, _sr, format="wav", encoding="PCM_S", bits_per_sample=16)
    return _master(buf.getvalue(), text, language_id)


def _master(raw_wav: bytes, text: str, language_id: str) -> bytes:
    """Apply the calibrated master and pull rushed takes back to the target pace.

    Kept in ffmpeg so the EQ/de-ess/loudness chain is one well-tested pass rather than
    hand-rolled numpy. If ffmpeg is unavailable the raw render is returned unchanged:
    an unmastered but audible voice beats a failed generation.
    """
    import subprocess
    import tempfile

    try:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "raw.wav"
            src.write_bytes(raw_wav)
            dur = _wav_seconds(raw_wav)
            chars = len(re.sub(r"\s+", " ", text).strip())
            target = chars / TARGET_CPS.get(language_id, 14.5)
            # Hindi may be slowed up to 10%: a take that lands 8 s against a 5 s target has
            # its pauses stretched by the sampler, not by the model, and pulling it back
            # reads better than accepting a leaden read. Stretching further than that smears
            # formants audibly, so 1.10 is the ceiling. English keeps its speed-up-only clamp.
            hi = language_id == "hi"
            factor = 1.0 if not dur else min(1.10 if hi else 1.0,
                                            max(0.86 if hi else 0.84, target / dur))
            dst = Path(td) / "out.wav"
            pitch = _pitch_for(raw_wav, language_id)
            chain = (f"rubberband=pitch={pitch:.4f}:formant=preserved,"
                     f"rubberband=tempo={factor:.4f}:formant=preserved,"
                     f"{_post_filter(language_id)}")
            proc = subprocess.run(
                [_ffmpeg(), "-y", "-loglevel", "error", "-i", str(src),
                 "-af", chain, "-ac", "1", "-ar", str(_sr), str(dst)],
                capture_output=True, timeout=90, check=False,
            )
            if proc.returncode != 0 or not dst.is_file():
                tail = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()
                print(f"[tts] master skipped ({' | '.join(tail[-2:]) or 'ffmpeg error'})", flush=True)
                return raw_wav
            return dst.read_bytes()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"[tts] master skipped ({exc})", flush=True)
        return raw_wav


def _ffmpeg() -> str:
    import shutil

    return shutil.which("ffmpeg") or "ffmpeg"


def _estimate_f0(wav_bytes: bytes) -> float | None:
    """Median F0 of the take, via librosa pyin (accurate on breathy speech).

    A hand-rolled autocorrelation was tried first and proved unreliable here: it locked
    onto subharmonics and reported 128 Hz for a 212 Hz take, which then pitched the voice
    up a fifth. librosa is already in this environment, so use the real tracker and keep
    the result as a soft signal - _pitch_for() clamps whatever comes back.
    """
    if len(wav_bytes) < 44 or wav_bytes[:4] != b"RIFF":
        return None
    try:
        import librosa

        y, sample_rate = librosa.load(io.BytesIO(wav_bytes), sr=None, mono=True)
        if y.size < sample_rate // 2:
            return None
        f0, _, _ = librosa.pyin(np.asarray(y[: sample_rate * 8], dtype=np.float32),
                                fmin=70, fmax=400, sr=sample_rate)
        voiced = f0[~np.isnan(f0)]
        return float(np.median(voiced)) if voiced.size >= 5 else None
    except Exception as exc:  # noqa: BLE001 - pitch detection must never break synthesis
        print(f"[tts] pitch estimate skipped ({exc})", flush=True)
        return None


def _pitch_for(wav_bytes: bytes, language_id: str = "en") -> float:
    """Pitch factor that lands the take on TARGET_F0[language_id], clamped to PITCH_BOUNDS.

    The clamp matters: a mis-estimate on a breathy or very short take must not be able
    to drag the formants down into the male register, which is the failure this whole
    path exists to avoid.
    """
    target = TARGET_F0.get(language_id, TARGET_F0["en"])
    f0 = _estimate_f0(wav_bytes)
    if not f0:
        return PITCH
    low, high = PITCH_BOUNDS
    return min(high, max(low, target / f0))


def _prosody(wav, sr: int) -> dict:
    """Pitch movement, brightness and median F0 of a take, as plain floats.

    ``move`` is the mean absolute frame-to-frame change of the smoothed log-F0 contour
    (semitones per 10 ms) — the numeric stand-in for "tonal shift". A flat read sits near
    0.45, the approved Hindi delivery at 0.70.
    """
    import numpy as np

    a = wav.squeeze().float().cpu().numpy() if hasattr(wav, "cpu") else np.asarray(wav, dtype=np.float32)
    a = a.mean(axis=0) if a.ndim > 1 else a
    frame, hop = int(0.04 * sr), int(0.01 * sr)
    f0: list[float] = []
    for i in range(0, max(0, len(a) - frame), hop):
        w = a[i:i + frame].astype(np.float64)
        w = w - w.mean()
        if np.sqrt((w ** 2).mean()) < 0.008:
            continue
        c = np.correlate(w, w, "full")[frame - 1:]
        lo, hi = int(sr / 600), int(sr / 70)
        if hi >= len(c):
            continue
        seg = c[lo:hi]
        k = int(np.argmax(seg)) + lo
        if c[k] > 0.35 * c[0]:
            f0.append(sr / k)
    out = {"move": 0.0, "cent": 0.0, "f0": 0.0, "dur": len(a) / float(sr)}
    if len(f0) < 20:
        return out
    st = 12.0 * np.log2(np.asarray(f0) / 100.0)
    k = 9
    sm = np.convolve(st - np.median(st), np.ones(k) / k, "same")
    out["move"] = float(np.mean(np.abs(np.diff(sm))))
    out["f0"] = float(100.0 * 2 ** (np.median(st) / 12.0))
    spec = np.abs(np.fft.rfft(a / (np.abs(a).max() + 1e-9) * np.hanning(len(a)))) ** 2
    freqs = np.fft.rfftfreq(len(a), 1 / sr)
    out["cent"] = float((spec * freqs).sum() / (spec.sum() + 1e-12))
    return out


# Approved targets: movement 0.70 st/10 ms, centroid ~820 Hz on the reference take. Movement
# is what the ear calls expressiveness, so it carries most of the weight; brightness only
# breaks ties and punishes takes that drift thin (centroid > 1100) or dull (< 550).
#
# Pace matters as much as movement and is not optional: the same line was sampled anywhere
# from 4.38 s to 8.12 s, and a rushed 4.38 s take (14.4 chars/s against a 12.5 target) reads
# flat no matter how lively its contour is, because the pauses have been squeezed out. So a
# take landing on target_dur wins ties and a take 20% off target loses to a calmer one.
def _prosody_score(tag: dict, target_dur: float = 0.0, target_f0: float = 250.0) -> float:
    movement = min(1.0, tag["move"] / 0.75)
    brightness = max(0.0, 1.0 - abs(tag["cent"] - 820.0) / 420.0)
    if target_dur > 0 and tag.get("dur"):
        pace = max(0.0, 1.0 - abs(tag["dur"] - target_dur) / (0.25 * target_dur))
    else:
        pace = 1.0
    # Register is a hard constraint, not a nicety: the pitch stage can only move a take by
    # +-5%, so a dark take (186 Hz) stays dark all the way to the speaker and reads as a
    # different woman. Anything more than 60 Hz off the target is effectively disqualified.
    pitch = max(0.0, 1.0 - abs(tag["f0"] - target_f0) / 60.0) if tag.get("f0") else 0.0
    return 0.40 * movement + 0.20 * pace + 0.15 * brightness + 0.25 * pitch


def _wav_seconds(wav_bytes: bytes) -> float | None:
    """Duration of a PCM WAV, read from the header so no temp file is needed."""
    if len(wav_bytes) < 44 or wav_bytes[:4] != b"RIFF":
        return None
    channels = int.from_bytes(wav_bytes[22:24], "little")
    rate = int.from_bytes(wav_bytes[24:28], "little")
    bits = int.from_bytes(wav_bytes[34:36], "little")
    if not channels or not rate or not bits:
        return None
    frame = channels * max(1, bits // 8)
    return max(0.0, (len(wav_bytes) - 44) / (frame * rate))


class Handler(BaseHTTPRequestHandler):
    server_version = "StudioChatterbox/1.0"

    def log_message(self, fmt, *args):  # noqa: A003 - stdlib signature
        print(f"[tts] {self.address_string()} {fmt % args}", flush=True)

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
            "model": "Chatterbox-Multilingual-v2",
            "prompt": {v.name: str(v) for v in REF_BY_LANG.values() if v.is_file()},
            "pitch": {"fixed": PITCH, "target_f0": TARGET_F0, "bounds": list(PITCH_BOUNDS)},
            "post": {lang: _post_filter(lang) for lang in POST_GAINS},
            "master": MASTER,
            "sr": _sr,
            "languages": ["en", "hi"],
            "weights": str(WEIGHTS),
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
        except Exception as exc:  # model/GPU failure: surface a bounded reason
            global _last_error
            _last_error = f"{type(exc).__name__}: {exc}"[:500]
            print(f"[tts] generation failed: {_last_error}", flush=True)
            self._json(503, {"ok": False, "error": _last_error})
            return
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(audio)))
        self.end_headers()
        self.wfile.write(audio)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.getenv("STUDIO_CHATTERBOX_PORT", "8001")))
    args = parser.parse_args()
    ready, problem = weights_ready()
    print(f"[tts] weights={'ok' if ready else 'missing'} {problem or ''}", flush=True)
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"[tts] listening on http://127.0.0.1:{args.port} (lazy model load)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()