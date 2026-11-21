"""Provenance & labelling (GUARDRAILS H3/S3; docs/ARCHITECTURE.md §5 step 4, §7).

Every generated image gets:
  1. a burned-in, crop-surviving ``AI-GENERATED`` label (fixed bottom-left placement);
  2. embedded PNG text metadata (synthetic origin + provenance);
  3. a sidecar ``.c2pa.json`` manifest (C2PA-style assertions; not a signed credential).

The label is never stripped by the pipeline; the disclosure gate refuses approval without it.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LABEL_TEXT = "AI-GENERATED • fictional character"


def _font(size: int):
    for cand in (
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(cand, size)
        except Exception:
            continue
    return ImageFont.load_default()


def burn_label(image_path: str | Path, out_path: str | Path, *,
               persona: str = "", seed: int | None = None, model_hash: str = "") -> Path:
    """Burn the label in and write provenance metadata. Returns out_path."""
    src = Image.open(image_path).convert("RGB")
    w, h = src.size
    draw = ImageDraw.Draw(src, "RGBA")

    font = _font(max(14, int(h * 0.028)))
    pad_x = int(w * 0.03)
    pad_y = int(h * 0.02)
    # measure
    try:
        bbox = draw.textbbox((0, 0), LABEL_TEXT, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    except Exception:
        tw, th = int(w * 0.35), int(h * 0.03)
    bar_h = th + 2 * pad_y
    bar_w = tw + 2 * pad_x
    # fixed bottom-left placement, anchored to the corner so cropping from the top/right keeps it
    x0, y0 = int(w * 0.02), h - bar_h - int(h * 0.02)
    draw.rectangle([x0, y0, x0 + bar_w, y0 + bar_h], fill=(0, 0, 0, 165))
    draw.text((x0 + pad_x, y0 + pad_y), LABEL_TEXT, font=font, fill=(255, 255, 255, 255))

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "ai_generated": True,
        "synthetic_origin": True,
        "label": LABEL_TEXT,
        "persona": persona,
        "seed": seed,
        "model_hash": model_hash,
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    src.save(out, format="PNG", pnginfo=_png_text(meta))
    _write_sidecar(out, meta)
    return out


def _png_text(meta: dict):
    from PIL import PngImagePlugin

    info = PngImagePlugin.PngInfo()
    for k, v in meta.items():
        info.add_text(f"studio.{k}", str(v))
    return info


def _write_sidecar(image_path: Path, meta: dict) -> Path:
    sidecar = image_path.with_suffix(image_path.suffix + ".c2pa.json")
    manifest = {
        "spec": "C2PA-style sidecar (unsigned)",
        "assertions": [
            {"label": "c2pa.ai_generated", "value": True},
            {"label": "c2pa.synthetic_origin", "value": True},
            {"label": "c2pa.label", "value": LABEL_TEXT},
        ],
        "provenance": meta,
        "note": "Sidecar manifest for synthetic-origin discovery. Not a signed C2PA credential; "
                "a production deployment should sign with a real C2PA signer.",
    }
    sidecar.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return sidecar


def has_visible_label(image_path: str | Path) -> bool:
    """Cheap check: the PNG metadata flag is present (the burned label itself is visual)."""
    try:
        img = Image.open(image_path)
        return bool(img.text.get("studio.ai_generated") == "True" or
                    img.text.get("studio.synthetic_origin") == "True")
    except Exception:
        return False
