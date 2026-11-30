"""Provenance & labelling (GUARDRAILS H3/S3; docs/ARCHITECTURE.md section 5 step 4, section 7).

Every generated image gets:
  1. a burned-in ``AI-GENERATED`` label anchored to the bottom-left corner;
  2. embedded PNG text metadata (synthetic origin + provenance);
  3. a sidecar ``.c2pa.json`` manifest (C2PA-style assertions; not a signed credential).

The label is never stripped by the pipeline; the disclosure gate refuses approval without it.

**Owner decision (kanban t_e6eeb3ee):** keep the disclosure VISIBLE, but make it smaller and
lower-profile than the previous 165-alpha bar, while keeping it anchored to the bottom-left corner
so Instagram's top/right crops cannot remove it. Removing or concealing synthetic-origin disclosure
violates GUARDRAILS H3 and section 2 — that option was explicitly rejected by the owner.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LABEL_TEXT = "AI-GENERATED • fictional character"

# --- single tunable spec -------------------------------------------------------------
# Everything about the mark's appearance lives here so it can be tuned without touching call
# sites. Values chosen to stay legible at feed size (~1080px wide) while roughly halving the
# footprint of the previous 165-alpha bar.
LABEL_SPEC = {
    "font_scale": 0.015,      # font size as a fraction of image height (was 0.028)
    "min_font_px": 11,        # floor so small images stay readable
    "bar_alpha": 110,         # black plate opacity, 0-255 (was 165)
    "pad_x_ratio": 0.022,     # inner padding, fraction of width
    "pad_y_ratio": 0.014,     # inner padding, fraction of height
    "margin_x_ratio": 0.018,  # distance from left edge, fraction of width
    "margin_y_ratio": 0.018,  # distance from bottom edge, fraction of height
}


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


def label_geometry(width: int, height: int, spec: dict | None = None) -> dict:
    """Pure geometry for the burned-in mark. Exported so tests can assert placement."""
    s = {**LABEL_SPEC, **(spec or {})}
    font = _font(max(s["min_font_px"], int(height * s["font_scale"])))
    pad_x = max(2, int(width * s["pad_x_ratio"]))
    pad_y = max(1, int(height * s["pad_y_ratio"]))
    margin_x = int(width * s["margin_x_ratio"])
    margin_y = int(height * s["margin_y_ratio"])

    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    try:
        bbox = probe.textbbox((0, 0), LABEL_TEXT, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    except Exception:
        tw, th = int(width * 0.28), int(height * 0.02)

    bar_w, bar_h = tw + 2 * pad_x, th + 2 * pad_y
    x0 = margin_x
    y0 = height - margin_y - bar_h          # anchored to the bottom-left corner
    return {
        "font": font, "x0": x0, "y0": y0, "x1": x0 + bar_w, "y1": y0 + bar_h,
        "pad_x": pad_x, "pad_y": pad_y, "width": bar_w, "height": bar_h,
        "alpha": s["bar_alpha"],
    }


def burn_label(image_path: str | Path, out_path: str | Path, *,
               persona: str = "", seed: int | None = None, model_hash: str = "",
               spec: dict | None = None) -> Path:
    """Burn the label in and write provenance metadata. Returns out_path."""
    src = Image.open(image_path).convert("RGB")
    w, h = src.size
    draw = ImageDraw.Draw(src, "RGBA")

    g = label_geometry(w, h, spec)
    draw.rectangle([g["x0"], g["y0"], g["x1"], g["y1"]], fill=(0, 0, 0, g["alpha"]))
    draw.text((g["x0"] + g["pad_x"], g["y0"] + g["pad_y"]), LABEL_TEXT,
              font=g["font"], fill=(255, 255, 255, 255))

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "ai_generated": True,
        "synthetic_origin": True,
        "label": LABEL_TEXT,
        "persona": persona,
        "seed": seed,
        "model_hash": model_hash,
        "created_utc": datetime.now(UTC).isoformat(),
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


def sidecar_path_for(image_path: str | Path) -> Path:
    """The ``.c2pa.json`` manifest that accompanies an image (single source of truth)."""
    p = Path(image_path)
    return p.with_suffix(p.suffix + ".c2pa.json")


def _write_sidecar(image_path: Path, meta: dict) -> Path:
    sidecar = sidecar_path_for(image_path)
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
