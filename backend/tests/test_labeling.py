"""H3/S3: label burn-in + provenance metadata + sidecar, and the subtle-mark spec (t_e6eeb3ee)."""

from __future__ import annotations

import json

from PIL import Image, ImageChops, ImageDraw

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


# --- owner decision t_e6eeb3ee: smaller, subtle, still visible and crop-resistant ----------


def _old_geometry(width, height):
    """Reproduce the pre-change geometry so the shrink is measurable."""
    font = labeling._font(max(14, int(height * 0.028)))
    pad_x, pad_y = int(width * 0.03), int(height * 0.02)
    bbox = ImageDraw.Draw(Image.new("RGB", (8, 8))).textbbox(
        (0, 0), labeling.LABEL_TEXT, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    return {"width": tw + 2 * pad_x, "height": th + 2 * pad_y, "alpha": 165}


def test_mark_sits_in_the_bottom_left_corner():
    w, h = 1024, 1024
    g = labeling.label_geometry(w, h)
    assert g["x0"] < w * 0.1, f"mark not near the left edge: {g['x0']}"
    assert g["y1"] > h * 0.9, f"mark not near the bottom edge: {g['y1']}"
    assert g["x1"] <= w and g["y0"] >= 0, "mark runs off the canvas"


def test_mark_is_smaller_than_the_previous_design():
    """Owner asked for a smaller/subtler mark; assert the footprint actually shrank."""
    for size in ((1024, 1024), (1080, 1350)):
        new = labeling.label_geometry(*size)
        old = _old_geometry(*size)
        assert new["width"] < old["width"], f"{size}: width did not shrink"
        assert new["height"] < old["height"], f"{size}: height did not shrink"
        assert new["alpha"] < old["alpha"], f"{size}: alpha did not drop"


def test_mark_survives_top_and_right_crops():
    """The point of corner anchoring: Instagram's usual crops keep the disclosure."""
    w, h = 1080, 1350
    g = labeling.label_geometry(w, h)
    cropped_w, cropped_h = int(w * 0.75), int(h * 0.70)   # right 25%, top 30%
    assert g["x1"] <= cropped_w, "mark would be cut by a right crop"
    assert g["y0"] >= h - cropped_h, "mark would be cut by a top crop"


def test_appearance_is_configurable_from_one_place():
    g_default = labeling.label_geometry(1024, 1024)
    g_tuned = labeling.label_geometry(1024, 1024, {"bar_alpha": 60, "font_scale": 0.01})
    assert g_tuned["alpha"] != g_default["alpha"]
    assert g_tuned["height"] < g_default["height"]


def test_all_three_disclosure_layers_still_written(tmp_path):
    src = tmp_path / "src.png"
    Image.new("RGB", (800, 800), (40, 40, 40)).save(src)
    out = tmp_path / "out.png"
    labeling.burn_label(src, out, persona="zoya-khan", seed=7, model_hash="ckpt:7")

    # 1. burned-in pixels
    assert ImageChops.difference(
        Image.open(src).convert("RGB"), Image.open(out).convert("RGB")
    ).getbbox() is not None
    # 2. PNG text metadata
    meta = Image.open(out).text
    assert meta.get("studio.ai_generated") == "True"
    # 3. sidecar manifest
    sidecar = json.loads(out.with_suffix(out.suffix + ".c2pa.json").read_text(encoding="utf-8"))
    labels = {a["label"] for a in sidecar["assertions"]}
    assert {"c2pa.ai_generated", "c2pa.synthetic_origin", "c2pa.label"} <= labels


def test_disclosure_is_not_hidden_or_transparent_only():
    """Guard against a future 'make it invisible' regression: alpha must stay legible."""
    g = labeling.label_geometry(1024, 1024)
    assert g["alpha"] >= 80, f"label plate too faint to read at feed size (alpha={g['alpha']})"
    assert g["height"] >= 12, "label text too small to read"
