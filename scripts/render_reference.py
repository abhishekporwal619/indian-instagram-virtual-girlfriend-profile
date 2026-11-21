#!/usr/bin/env python3
"""Render the canonical reference sheets LOCALLY (task t_54c4d672 / M1).

For each persona, renders four views (front, 3/4, profile, neutral) with the locked
descriptors and a fixed base seed, saves them under assets/personas/<slug>/reference/,
builds a contact sheet, and updates the IdentityKit's canonical_refs + face_embedding_ref.

Requires ComfyUI on 127.0.0.1:8188 with the SDXL checkpoint present.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from PIL import Image, ImageDraw  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import init_db  # noqa: E402
from app.main import seed_personas  # noqa: E402
from app.models import IdentityKit, Persona  # noqa: E402
from app.services.content_service import image_prompt_from_kit  # noqa: E402
from app.services.image_client import DEFAULT_IP_WEIGHT, ImageClient  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from app.db import get_engine  # noqa: E402

VIEWS = {
    "front": {"pose": "front-facing portrait, direct gaze, neutral expression"},
    "three_quarter": {"pose": "three-quarter view, head turned slightly, neutral expression"},
    "profile": {"pose": "profile view, looking to the side, neutral expression"},
    "neutral": {"pose": "front-facing portrait, neutral relaxed expression, even lighting"},
}


def contact_sheet(paths: list[Path], out: Path, labels: list[str]) -> None:
    thumbs = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        im.thumbnail((512, 512))
        thumbs.append(im)
    w = sum(t.width for t in thumbs) + 20 * (len(thumbs) + 1)
    h = max(t.height for t in thumbs) + 80
    sheet = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    x = 20
    for t, lab in zip(thumbs, labels):
        sheet.paste(t, (x, 20))
        d.text((x, 20 + t.height + 10), lab, fill=(20, 20, 20))
        x += t.width + 20
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--persona", default=None)
    ap.add_argument("--width", type=int, default=1024)
    ap.add_argument("--height", type=int, default=1024)
    ap.add_argument("--identity-mode", choices=["fixed_seed", "ip_adapter"],
                    default="ip_adapter",
                    help="ip_adapter conditions every view on the rendered front view")
    ap.add_argument("--ip-weight", type=float, default=DEFAULT_IP_WEIGHT)
    ap.add_argument("--force", action="store_true", help="re-render existing views")
    args = ap.parse_args()

    # SDXL-base duplicates the subject into side-by-side figures below ~768px on this stack;
    # the canonical sheet must be single-subject, so refuse small sizes outright.
    if args.width < 1024 or args.height < 1024:
        raise SystemExit("--width/--height must be >= 1024 (smaller sizes render duplicated subjects)")

    init_db()
    seed_personas()
    s = get_settings()
    client = ImageClient()

    with Session(get_engine()) as session:
        personas = list(session.exec(select(Persona)).all())
        if args.persona:
            personas = [p for p in personas if p.slug == args.persona]

        for p in personas:
            kit = session.exec(
                select(IdentityKit).where(IdentityKit.persona_id == p.id,
                                          IdentityKit.status == "active")
            ).first()
            base = ROOT / "assets" / "personas" / p.slug
            ref_dir = base / "reference"
            ref_dir.mkdir(parents=True, exist_ok=True)

            paths = []
            anchor: Path | None = None
            for i, (view, kw) in enumerate(VIEWS.items()):
                out = ref_dir / f"{view}.png"
                if args.force and out.exists():
                    out.unlink()
                if out.exists():
                    print(f"  {p.slug}/{view}: exists, skipping")
                    paths.append(out)
                    if view == "front":
                        anchor = out
                    continue
                prompt = image_prompt_from_kit(
                    kit, pose=kw["pose"], lighting="soft even studio light",
                    location="plain neutral studio backdrop",
                )
                neg = ", ".join(kit.negative_prompt_list or [])
                neg += ", multiple people, duplicate person, two faces, cloned face"
                seed = int((kit.seed_policy or {}).get("base_seed", 1000)) + i
                # The front view is the anchor; every later view is conditioned on it so
                # the sheet stays one identity instead of four loosely-related faces.
                ref = anchor if (args.identity_mode == "ip_adapter" and anchor) else None
                mode = "ip_adapter" if ref else "fixed_seed"
                print(f"  {p.slug}/{view}: rendering (seed {seed}, mode {mode})…")
                data = client.generate(prompt, neg, seed=seed,
                                       width=args.width, height=args.height,
                                       identity_mode=mode,
                                       reference_path=ref,
                                       ip_weight=args.ip_weight)
                out.write_bytes(data)
                paths.append(out)
                if view == "front":
                    anchor = out
                print(f"    wrote {out}")

            sheet = base / "reference_sheet.png"
            contact_sheet(paths, sheet, list(VIEWS.keys()))
            print(f"  {p.slug}: contact sheet → {sheet}")

            rel = [str(x.relative_to(ROOT)) for x in paths]
            kit.canonical_refs = {"views": rel}
            kit.face_embedding_ref = rel[-1]
            session.add(kit)
            # keep identity_kit.json in sync
            (base / "identity_kit.json").write_text(json.dumps({
                "persona_slug": p.slug, "version": kit.version,
                "canonical_refs": kit.canonical_refs,
                "locked_descriptors": kit.locked_descriptors,
                "wardrobe_tokens": kit.wardrobe_tokens, "palette": kit.palette,
                "negative_prompt_list": kit.negative_prompt_list,
                "seed_policy": kit.seed_policy, "camera_defaults": kit.camera_defaults,
                "face_embedding_ref": kit.face_embedding_ref,
                "model_hash": kit.model_hash, "status": kit.status,
            }, indent=2, ensure_ascii=False), encoding="utf-8")
        session.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
