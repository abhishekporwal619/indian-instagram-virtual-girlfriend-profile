"""Identity consistency scoring (docs/CONSISTENCY_RUBRIC.md).

Face embedding via InsightFace (local, onnxruntime CPU). Cosine similarity against the
canonical reference sheet. A deterministic perceptual-hash fallback is provided for tests
and for machines where InsightFace is not installed; it is clearly labelled and never
silently substituted in production scoring.
"""

from __future__ import annotations

import math
from pathlib import Path

import imagehash
from PIL import Image

from ..config import get_settings

THRESHOLD = None  # read from settings at call time


class EmbeddingError(RuntimeError):
    pass


class FaceEmbedder:
    """Protocol-like base. ``embed`` returns a 512-d (or model-native) float vector."""

    name = "base"

    def embed(self, image_path: str | Path) -> list[float]:
        raise NotImplementedError


class InsightFaceEmbedder(FaceEmbedder):
    """Local InsightFace buffalo_l. Lazily imported so the rest of the app runs without it."""

    name = "insightface-buffalo_l"

    def __init__(self, model_dir: str | Path | None = None, det_size=(640, 640)):
        s = get_settings()
        self.model_dir = Path(model_dir or (s.models_dir / "insightface"))
        self.det_size = det_size
        self._app = None

    def _load(self):
        if self._app is None:
            try:
                from insightface.app import FaceAnalysis  # type: ignore
            except Exception as exc:  # pragma: no cover
                raise EmbeddingError(
                    "InsightFace is not installed. Install onnxruntime + insightface and the "
                    "buffalo_l model (docs/LOCAL_STACK.md section 6)."
                ) from exc
            self.model_dir.mkdir(parents=True, exist_ok=True)
            self._app = FaceAnalysis(name="buffalo_l", root=str(self.model_dir),
                                     providers=["CPUExecutionProvider"])
            self._app.prepare(ctx_id=-1, det_size=self.det_size)
        return self._app

    def embed(self, image_path: str | Path) -> list[float]:
        import numpy as np  # local import

        app = self._load()
        img = Image.open(image_path).convert("RGB")
        arr = np.array(img)
        faces = app.get(arr)
        if not faces:
            raise EmbeddingError(f"no face detected in {image_path}")
        vec = faces[0].normed_embedding
        return [float(x) for x in vec]


class HashEmbedder(FaceEmbedder):
    """Deterministic fallback: phash bits as a vector. NOT a face embedding.

    Used only when ``STUDIO_ALLOW_HASH_EMBEDDER=1`` or in tests. Scores from this embedder
    are tagged ``embedder='phash'`` and are not used to certify the rubric threshold.
    """

    name = "phash-fallback"

    def embed(self, image_path: str | Path) -> list[float]:
        img = Image.open(image_path).convert("L")
        h = imagehash.phash(img, hash_size=16)
        bits = h.hash.flatten()
        return [1.0 if b else -1.0 for b in bits]


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class ReferenceNotFound(RuntimeError):
    """Raised when no canonical reference view could be resolved.

    Deliberately an error rather than a low score: returning 0.0 here would look exactly like a
    badly-drifted render, so a path bug would silently burn every retry and reject good images.
    """


def score_against_reference(
    candidate: str | Path,
    reference_paths: list[str | Path],
    embedder: FaceEmbedder,
) -> float:
    """Max cosine similarity between the candidate and any canonical reference view."""
    cand = embedder.embed(candidate)
    best = 0.0
    resolved = 0
    for ref in reference_paths:
        if not Path(ref).exists():
            continue
        resolved += 1
        best = max(best, cosine(cand, embedder.embed(ref)))
    if resolved == 0:
        raise ReferenceNotFound(
            f"no canonical reference view resolved for {candidate} "
            f"(checked {len(reference_paths)} path(s); cwd={Path.cwd()})"
        )
    return best


def phash_of(image_path: str | Path) -> str:
    return str(imagehash.phash(Image.open(image_path).convert("RGB"), hash_size=16))


def phash_hamming(a: str, b: str) -> int:
    return imagehash.hex_to_hash(a) - imagehash.hex_to_hash(b)


def get_embedder() -> FaceEmbedder:
    s = get_settings()
    if s.models_dir.joinpath("insightface").exists():
        return InsightFaceEmbedder()
    if s.allow_hash_embedder:
        # Explicitly opted in; scores from this embedder are labelled via ``name``
        # and are test-only, never proof of the rubric threshold (section 5).
        return HashEmbedder()
    raise EmbeddingError(
        "InsightFace models unavailable and STUDIO_ALLOW_HASH_EMBEDDER is not set; "
        "refusing a silent fallback scorer (docs/CONSISTENCY_RUBRIC.md section 5)"
    )
