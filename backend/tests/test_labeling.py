"""H3/S3: label burn-in + provenance metadata + sidecar."""

from __future__ import annotations

from PIL import Image, ImageChops

from app.services import labeling


def test_label_is_visible_and_metadata_written(tmp_path):
    src = tmp_path / "src.png"
    Image.new("RGB", (400, 400), (120, 120, 120)).save(src)
    out = tmp_path / "out.png"
    labeling.burn_label(src, out, persona="ananya-iyer", seed=42, model_hash="ckpt:42")

    a = Image.open(src).convert("RGB")
    b = Image.open(out).convert("RGB")
    diff = ImageChops.difference(a, b)
    assert diff.getbbox() is not None, "label did not change pixels"

    meta = Image.open(out).text
    assert meta.get("studio.ai_generated") == "True"
    assert meta.get("studio.synthetic_origin") == "True"
    assert meta.get("studio.persona") == "ananya-iyer"
    assert labeling.has_visible_label(out) is True

    sidecar = out.with_suffix(out.suffix + ".c2pa.json")
    assert sidecar.exists()
    assert "c2pa.ai_generated" in sidecar.read_text(encoding="utf-8")
