"""Local explicitness / NSFW filter (GUARDRAILS H5).

Runs a ViT image classifier entirely on CPU through ``onnxruntime`` — no network call, no GPU
contention with diffusion, no dependency beyond what is already in the project venv. The model
is the ONNX export of ``Falconsai/nsfw_image_detection`` (binary: ``normal`` | ``nsfw``,
224x224 input, normalise to mean/std 0.5), fetched by ``scripts/bootstrap_models.sh``.

Contract with the pipeline: every image MUST be checked before it can become a draft.

* ``p(nsfw) >= threshold`` -> unsafe.
* filter cannot run (missing weights, bad file, runtime error) -> :class:`SafetyError`. The
  pipeline treats that as *unverified*, not as safe: with ``safety_required=true`` (the
  default) the render is retried and then rejected with reason ``safety_unavailable``.
  An unchecked image must never reach an approval queue.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

IMAGE_SIZE = 224
_MEAN = np.array([0.5, 0.5, 0.5], dtype=np.float32)
_STD = np.array([0.5, 0.5, 0.5], dtype=np.float32)


class SafetyError(RuntimeError):
    """The filter could not produce a verdict (as opposed to producing 'unsafe')."""


class SafetyVerdict:
    __slots__ = ("safe", "nsfw_prob", "threshold", "error")

    def __init__(self, safe: bool, nsfw_prob: float, threshold: float, error: str | None = None):
        self.safe = safe
        self.nsfw_prob = nsfw_prob
        self.threshold = threshold
        self.error = error

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (f"SafetyVerdict(safe={self.safe} p_nsfw={self.nsfw_prob:.4f} "
                f"threshold={self.threshold})")


def preprocess(image: Image.Image) -> np.ndarray:
    """Resize -> rescale to [0,1] -> normalise -> NCHW float32 (ViTFeatureExtractor parity)."""
    img = image.convert("RGB").resize((IMAGE_SIZE, IMAGE_SIZE), Image.BILINEAR)
    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = (arr - _MEAN) / _STD
    return np.ascontiguousarray(arr.transpose(2, 0, 1)[None, ...])


_session = None
_session_path: str | None = None


def _get_session(model_path):
    """Load (and cache) the ONNX session. Cached per path so tests can swap models."""
    global _session, _session_path
    if _session is not None and _session_path == str(model_path):
        return _session

    import onnxruntime as ort  # imported lazily so the rest of the app works without it

    if not model_path.exists():
        raise SafetyError(
            f"safety model not found at {model_path} — run scripts/bootstrap_models.sh"
        )
    # CPU-only on purpose: keep the GPU free for diffusion.
    _session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    _session_path = str(model_path)
    return _session


def classify(image: Image.Image, model_path, threshold: float) -> float:
    """Return p(nsfw) for a PIL image. Raises SafetyError when inference fails."""
    session = _get_session(model_path)
    inputs = session.get_inputs()
    if not inputs:
        raise SafetyError("safety model exposes no inputs")
    name = inputs[0].name
    try:
        logits = session.run(None, {name: preprocess(image)})[0]
    except Exception as exc:  # noqa: BLE001 - surfaced verbatim to the audit log
        raise SafetyError(f"safety inference failed: {exc}") from exc

    row = np.asarray(logits, dtype=np.float64).reshape(-1)
    if row.size >= 2:
        # single-label classification head: softmax over both classes
        shifted = row - row.max()
        exp = np.exp(shifted)
        probs = exp / exp.sum()
        return float(probs[-1])
    return float(1.0 / (1.0 + np.exp(-float(row[-1]))))


def check(image_source, model_path=None, threshold: float | None = None) -> SafetyVerdict:
    """Score a file path / bytes / PIL image. Never raises for a content verdict.

    A filter failure is reported as ``SafetyVerdict(safe=False, error=...)`` rather than raised:
    the caller must distinguish "unsafe" from "unverified", and both block the render under
    ``safety_required``.
    """
    from ..config import get_settings

    s = get_settings()
    path = model_path or s.safety_model_path
    thr = s.safety_threshold if threshold is None else threshold

    # Fail on a missing weights file *before* touching the image: otherwise the reported reason
    # depends on whether onnxruntime can decode it, and a config error masquerades as a decode
    # error (surfaced by CI, where onnxruntime is not installed).
    weights = Path(path) if path else None
    if weights is None or not weights.exists():
        return SafetyVerdict(safe=False, nsfw_prob=1.0, threshold=thr,
                             error=f"safety model not found at {weights}"
                                   " — run scripts/bootstrap_models.sh")

    try:
        if isinstance(image_source, Image.Image):
            img = image_source
        elif isinstance(image_source, (bytes, bytearray)):
            img = Image.open(__import__("io").BytesIO(bytes(image_source)))
        else:
            img = Image.open(image_source)
        prob = classify(img, path, thr)
    except SafetyError as exc:
        return SafetyVerdict(safe=False, nsfw_prob=1.0, threshold=thr, error=str(exc))
    except Exception as exc:  # noqa: BLE001 - unreadable/corrupt image is unverified, not safe
        return SafetyVerdict(safe=False, nsfw_prob=1.0, threshold=thr,
                             error=f"could not read image: {exc}")

    return SafetyVerdict(safe=prob < thr, nsfw_prob=prob, threshold=thr)
