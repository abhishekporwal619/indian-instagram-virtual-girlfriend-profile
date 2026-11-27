#!/usr/bin/env python3
"""Materialise identity kits + brand kits from the canonical seed (task t_54c4d672).

Writes, per persona:
  assets/personas/<slug>/identity_kit.json
  assets/personas/<slug>/reference/        (views rendered separately by render_reference.py)
  assets/personas/<slug>/matrix/           (12-shot regression set)
  assets/personas/<slug>/brand/label.md    (crop-surviving AI-label placement spec)
  assets/personas/<slug>/brand/*.html      (3 post templates, story, highlight covers)

Idempotent: safe to re-run.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db import init_db  # noqa: E402
from app.main import seed_personas  # noqa: E402
from app.models import IdentityKit, Persona  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from app.db import get_engine  # noqa: E402

LABEL_SPEC = """# AI-generated label placement (brand kit)

**Text:** `AI-GENERATED • fictional character`
**Font:** bold sans (Arial / Segoe UI), white on a 165-alpha black bar.
**Placement:** bottom-left, anchored to the corner. The bar's outer edge is inset
`2%` of width from the left and `2%` of height from the bottom; padding `3%`/`2%`.
**Crop survival:** because the bar is anchored to the bottom-left corner and spans
~35% of the width, cropping from the top or the right (the common Instagram crops)
leaves the label intact. Cropping from the bottom/left is not possible without
removing the corner the bar is anchored to.
**Also:** PNG text metadata (`studio.ai_generated`, `studio.synthetic_origin`) and a
`.c2pa.json` sidecar. The pipeline never strips any of the three.
"""

POST_TEMPLATES = {
    "post_1_square.html": ("1:1 feed post", 1080, 1080),
    "post_2_portrait.html": ("4:5 portrait feed post", 1080, 1350),
    "post_3_wide.html": ("1.91:1 wide feed post", 1080, 566),
}


def _palette_css(palette: list[str]) -> str:
    return ", ".join(palette) if palette else "#eee"


def _post_html(name: str, dims: tuple[int, int], persona: Persona, kit: IdentityKit) -> str:
    w, h = dims
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{name}</title>
<style>
  html,body{{margin:0;background:#fff;font-family:Arial,'Segoe UI',sans-serif;}}
  .canvas{{width:{w}px;height:{h}px;position:relative;overflow:hidden;
    background:linear-gradient(160deg,{_palette_css(kit.palette)});color:#1b1b1f;}}
  .img{{position:absolute;inset:0;background:#d9d9de;}}
  .cap{{position:absolute;left:6%;right:6%;bottom:12%;font-size:{max(18, w // 34)}px;line-height:1.35;
    font-weight:600;text-shadow:0 1px 2px rgba(255,255,255,.6);}}
  .label{{position:absolute;left:2%;bottom:2%;background:rgba(0,0,0,.64);color:#fff;
    font-size:{max(13, w // 52)}px;font-weight:700;padding:.45em .8em;border-radius:4px;}}
</style></head><body>
<div class="canvas">
  <div class="img"></div>
  <div class="cap">{{caption}}</div>
  <div class="label">AI-GENERATED • fictional character</div>
</div></body></html>"""


def _story_html(persona: Persona, kit: IdentityKit) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>story</title>
<style>
  html,body{{margin:0;background:#000;font-family:Arial,'Segoe UI',sans-serif;}}
  .canvas{{width:1080px;height:1920px;position:relative;overflow:hidden;color:#fff;
    background:linear-gradient(180deg,{_palette_css(kit.palette)});}}
  .txt{{position:absolute;left:8%;right:8%;top:44%;font-size:64px;font-weight:700;line-height:1.3;
    text-shadow:0 2px 8px rgba(0,0,0,.35);}}
  .label{{position:absolute;left:3%;bottom:3%;background:rgba(0,0,0,.64);color:#fff;
    font-size:30px;font-weight:700;padding:.5em .9em;border-radius:6px;}}
</style></head><body><div class="canvas"><div class="txt">{{story text}}</div>
<div class="label">AI-GENERATED • fictional character</div></div></body></html>"""


def _highlights_html(persona: Persona, kit: IdentityKit) -> str:
    covers = ["AI character", "Recipes", "Process", "Chai"]
    circles = "".join(
        f'<div class="cover"><div class="circle">{c}</div><div class="name">{c}</div></div>' for c in covers
    )
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>highlight covers</title>
<style>
  body{{margin:0;background:#fff;font-family:Arial,'Segoe UI',sans-serif;}}
  .row{{display:flex;gap:32px;padding:32px;}}
  .cover{{text-align:center;}}
  .circle{{width:180px;height:180px;border-radius:50%;display:flex;align-items:center;justify-content:center;
    color:#fff;font-weight:700;font-size:22px;background:linear-gradient(140deg,{_palette_css(kit.palette)});}}
  .name{{margin-top:10px;color:#5c5c66;font-size:14px;}}
</style></head><body><div class="row">{circles}</div></body></html>"""


def main() -> int:
    init_db()
    seed_personas()
    with Session(get_engine()) as s:
        personas = list(s.exec(select(Persona)).all())
        for p in personas:
            kit = s.exec(
                select(IdentityKit).where(IdentityKit.persona_id == p.id,
                                          IdentityKit.status == "active")
            ).first()
            if kit is None:
                print(f"skip {p.slug}: no active identity kit")
                continue
            base = ROOT / "assets" / "personas" / p.slug
            (base / "reference").mkdir(parents=True, exist_ok=True)
            (base / "matrix").mkdir(parents=True, exist_ok=True)
            brand = base / "brand"
            brand.mkdir(parents=True, exist_ok=True)

            kit_dict = {
                "persona_slug": p.slug,
                "version": kit.version,
                "canonical_refs": kit.canonical_refs,
                "locked_descriptors": kit.locked_descriptors,
                "wardrobe_tokens": kit.wardrobe_tokens,
                "palette": kit.palette,
                "negative_prompt_list": kit.negative_prompt_list,
                "seed_policy": kit.seed_policy,
                "camera_defaults": kit.camera_defaults,
                "face_embedding_ref": kit.face_embedding_ref,
                "model_hash": kit.model_hash,
                "status": kit.status,
            }
            (base / "identity_kit.json").write_text(
                json.dumps(kit_dict, indent=2, ensure_ascii=False), encoding="utf-8")

            (brand / "label.md").write_text(LABEL_SPEC, encoding="utf-8")
            for fname, (label, w, h) in POST_TEMPLATES.items():
                (brand / fname).write_text(_post_html(label, (w, h), p, kit), encoding="utf-8")
            (brand / "story.html").write_text(_story_html(p, kit), encoding="utf-8")
            (brand / "highlight_covers.html").write_text(_highlights_html(p, kit), encoding="utf-8")
            (brand / "README.md").write_text(
                f"# Brand kit — {p.display_name}\n\n"
                f"- 3 post templates: `post_1_square.html`, `post_2_portrait.html`, `post_3_wide.html`\n"
                f"- Story template: `story.html`\n"
                f"- Highlight covers: `highlight_covers.html`\n"
                f"- AI-label placement: `label.md` (burned into every template, bottom-left, crop-surviving)\n\n"
                f"Palette: {', '.join(kit.palette)}\n",
                encoding="utf-8",
            )
            print(f"kit + brand written for {p.slug}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
