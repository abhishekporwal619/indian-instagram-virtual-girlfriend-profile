#!/usr/bin/env python3
"""Render + score the 12-shot consistency matrix (task t_54c4d672 / docs/CONSISTENCY_RUBRIC.md).

12 shots = 3 poses x 2 lighting x 2 outfits, location alternating per pose. Each shot is
scored against the canonical reference sheet; results land in
assets/personas/<slug>/matrix/scores.json. Pass criterion: >= 11/12 at >= threshold.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings
from app.db import (
    get_engine,
    init_db,
)
from app.main import seed_personas
from app.models import IdentityKit, Persona
from app.services.consistency import get_embedder, score_against_reference
from app.services.content_service import image_prompt_from_kit
from app.services.image_client import DEFAULT_IP_WEIGHT, ImageClient
from app.services.labeling import burn_label
from app.services.model_identity import checkpoint_model_hash
from sqlmodel import Session, select

POSES = ["front-facing", "three-quarter", "profile"]
LIGHTING = ["soft window light", "courtyard shade, warm bounce"]
OUTFITS = ["wardrobe A (kit)", "wardrobe B (kit alternate)"]
LOCATIONS = ["kitchen table", "courtyard", "market / café"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--persona", default=None)
    ap.add_argument("--width", type=int, default=1024)
    ap.add_argument("--height", type=int, default=1024)
    ap.add_argument("--identity-mode", choices=["fixed_seed", "ip_adapter"],
                    default="ip_adapter")
    ap.add_argument("--ip-weight", type=float, default=DEFAULT_IP_WEIGHT)
    ap.add_argument("--force", action="store_true", help="re-render existing shots")
    args = ap.parse_args()

    if args.width < 1024 or args.height < 1024:
        raise SystemExit("--width/--height must be >= 1024 (smaller sizes render duplicated subjects)")

    init_db()
    seed_personas()
    s = get_settings()
    client = ImageClient()
    embedder = get_embedder()
    threshold = s.consistency_threshold

    with Session(get_engine()) as session:
        personas = list(session.exec(select(Persona)).all())
        if args.persona:
            personas = [p for p in personas if p.slug == args.persona]

        for p in personas:
            kit = session.exec(
                select(IdentityKit).where(IdentityKit.persona_id == p.id,
                                          IdentityKit.status == "active")
            ).first()
            if kit is None:
                print(f"{p.slug}: SKIP — no active identity kit (killed/verification persona)")
                continue
            base = ROOT / "assets" / "personas" / p.slug
            mdir = base / "matrix"
            mdir.mkdir(parents=True, exist_ok=True)
            refs = [str(ROOT / r) for r in (kit.canonical_refs or {}).get("views", [])]
            refs = [r for r in refs if Path(r).exists()]
            if not refs:
                print(f"{p.slug}: no reference sheet yet — run render_reference.py first")
                continue
            anchor_ref = str(ROOT / "assets" / "personas" / p.slug /
                             "reference" / "front.png")
            if not Path(anchor_ref).exists():
                anchor_ref = refs[0]
                print(f"{p.slug}: no front ref, anchoring on {Path(anchor_ref).name}")

            scores = []
            idx = 0
            for pose in POSES:
                for light in LIGHTING:
                    for outfit in OUTFITS:
                        idx += 1
                        loc = LOCATIONS[(idx - 1) % len(LOCATIONS)]
                        shot = mdir / f"shot_{idx:02d}.png"
                        if args.force and shot.exists():
                            shot.unlink()
                        if not shot.exists():
                            prompt = image_prompt_from_kit(
                                kit, pose=f"{pose} portrait", lighting=light,
                                outfit=outfit, location=loc,
                            )
                            neg = ", ".join(kit.negative_prompt_list or [])
                            neg += ", multiple people, duplicate person, two faces, cloned face"
                            seed = int((kit.seed_policy or {}).get("base_seed", 1000)) + idx
                            print(f"  {p.slug} shot {idx:02d}: rendering…")
                            data = client.generate(
                                prompt, neg, seed=seed,
                                width=args.width, height=args.height,
                                identity_mode=args.identity_mode,
                                reference_path=anchor_ref,
                                ip_weight=args.ip_weight)
                            raw = mdir / f".raw_{idx:02d}.png"
                            raw.write_bytes(data)
                            burn_label(raw, shot, persona=p.slug, seed=seed,
                                       model_hash=client.checkpoint)
                            raw.unlink(missing_ok=True)
                        score = score_against_reference(shot, refs, embedder)
                        scores.append({
                            "shot": shot.name, "pose": pose, "lighting": light,
                            "outfit": outfit, "location": loc,
                            "score": round(score, 4), "threshold": threshold,
                            "verdict": "pass" if score >= threshold else "fail",
                        })
                        print(f"    score {score:.3f} {'PASS' if score >= threshold else 'FAIL'}")

            passed = sum(1 for x in scores if x["verdict"] == "pass")
            # A perceptual-hash fallback is explicitly not allowed to certify the
            # identity matrix (docs/CONSISTENCY_RUBRIC.md section 5). Record which embedder
            # produced the numbers instead of leaving an unexplained float on disk.
            verified = embedder.name == "insightface-buffalo_l"
            model_hash = checkpoint_model_hash(client.checkpoint)
            summary = {
                "persona": p.slug, "shots": len(scores), "passed": passed,
                "threshold": threshold,
                "matrix_pass": bool(passed >= 11 and verified),
                "embedder": embedder.name,
                "model_hash": model_hash,
                "scored_at": datetime.now(UTC).isoformat(),
                "scores": scores,
            }
            (mdir / "scores.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
            # Pin the active kit to the checkpoint that produced these scores. An empty
            # hash means the UI must show "uncertified" even when 12/12 shots passed.
            kit.model_hash = model_hash
            session.add(kit)
            session.commit()
            print(f"{p.slug}: {passed}/{len(scores)} pass via {embedder.name} → matrix "
                  f"{'PASS' if summary['matrix_pass'] else 'FAIL/NOT CERTIFIED'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
