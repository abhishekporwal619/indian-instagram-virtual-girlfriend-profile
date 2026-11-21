"""Consistency scoring primitives."""

from __future__ import annotations

from app.services.consistency import HashEmbedder, cosine, phash_hamming, phash_of


def test_cosine():
    assert cosine([1, 0], [1, 0]) == 1.0
    assert abs(cosine([1, 0], [0, 1])) < 1e-9
    assert cosine([1, 0], [-1, 0]) == -1.0
    assert cosine([], []) == 0.0


def test_hash_embedder_is_deterministic(tmp_path):
    from PIL import Image

    p = tmp_path / "a.png"
    Image.new("RGB", (64, 64), (10, 200, 30)).save(p)
    e = HashEmbedder()
    assert e.embed(p) == e.embed(p)
    assert phash_of(p) == phash_of(p)
    assert phash_hamming(phash_of(p), phash_of(p)) == 0
