#!/usr/bin/env python3
"""Production image run: N images per persona through the real pipeline.

Goes through ``ContentService`` (not ImageClient directly) so every render is scored against the
canonical reference sheet, retried when below threshold, labelled, C2PA-marked, provenance-logged
and enqueued for approval — exactly the path the API/worker use.

Scenes come from each persona's 4-week calendar (``content/calendars/<slug>.md``).

Usage:
    scripts/generate_production.py                 # 20 per persona
    scripts/generate_production.py --per-persona 3 # smoke test
    scripts/generate_production.py --persona zoya-khan
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db import init_db  # noqa: E402
from app.main import seed_personas  # noqa: E402
from app.models import ContentItem  # noqa: E402
from app.services.content_service import ContentService, PipelineError  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from app.db import get_engine  # noqa: E402

SCENES: dict[str, list[str]] = {
    "ananya-iyer": [
        "the 6 am market run, cane basket in hand",
        "filter coffee at the stall, steel tumbler steaming",
        "the spice box open, one spice at a time",
        "weeknight one-pot meal, honest 25-minute timeline",
        "a fail dish, burnt edges, still plated honestly",
        "dinner for one, small plate, quiet kitchen",
        "what is in season, hosa mane tomatoes",
        "the broken emulsion, whisk resting",
        "late service, anonymised, pass tickets up",
        "a menu that died, crossed-out special",
        "hand-written recipe card with a turmeric stain",
        "the step that always fails, folding batter",
        "the market as a character, flower seller's crate",
        "what she did not buy, and why",
        "the pan close-up, ghee glistening",
        "her grandmother's grindstone in the corner",
        "monsoon window, rain on the kitchen grille",
        "tiffin carrier stacked for office lunch",
        "the honest verdict, tasting spoon mid-air",
        "courtyard shade, warm bounce, a mug of coffee",
    ],
    "meera-sharma": [
        "the same sketch at stage 1, pencil ghost lines",
        "the same sketch at stage 2, inked contours",
        "stage 3, the clean line she is happy with",
        "a rejected draft with the reason in the margin",
        "monsoon on the window, sketchbook shut",
        "the local train, hood up, sketching in the corner",
        "a street dog asleep near the chai stall",
        "a chai stall at dusk, steam rising",
        "making a 16-page zine, cutting and stapling",
        "the first zine sold, copy on the table",
        "stationery flat-lay, cheap versus fancy ink",
        "pencil-smudge close-up",
        "a page flip caught mid-motion",
        "a pigeon on the ledge, Chacha",
        "a client brief told as gentle comedy, anonymised",
        "a stranger who liked a sketch",
        "her desk by the window, evening light",
        "paper texture macro, the tooth of the sheet",
        "ink bottles lined up, labelled in her hand",
        "the city as material, skyline from the roof",
    ],
    "zoya-khan": [
        "couplet card on the desk, aaj ka sher",
        "practice sheet, qalam aur kaghaz",
        "the stroke that failed, crossed out",
        "the one that held, nastaliq drill",
        "the courtyard neem tree, dappled light",
        "rain on the old carved doors",
        "the bookshop she visits, stacks of Urdu poetry",
        "a teacup with a saffron rim",
        "a line underlined twice, margin note",
        "a class that went sideways, anonymised",
        "a finished commission, framed",
        "close-up of ink on paper",
        "the reading glasses on their chain",
        "courtyard light, late afternoon",
        "her notebook open at a fresh page",
        "calligraphy pens laid out in a row",
        "worn spines on the poetry shelf",
        "alphabet drills, the hookah of letters",
        "a letter she never sent",
        "evenings on the terrace, diary open",
    ],
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-persona", type=int, default=20)
    ap.add_argument("--persona", default=None)
    args = ap.parse_args()

    init_db()
    seed_personas()
    svc = ContentService()
    threshold = svc.s.consistency_threshold

    slugs = [args.persona] if args.persona else list(SCENES)
    report: dict[str, object] = {"threshold": threshold, "personas": {}}
    personas_report: dict[str, list[dict]] = {}
    failures = 0

    for slug in slugs:
        scenes = SCENES[slug][: args.per_persona]
        rows = []
        print(f"\n=== {slug}: {len(scenes)} images ===", flush=True)
        for i, scene in enumerate(scenes, 1):
            t0 = time.time()
            try:
                ids = svc.generate(slug, "image", prompt=scene, actor="system:production")
                item = None
                with Session(get_engine()) as s:
                    item = s.get(ContentItem, ids[0])
                row = {
                    "n": i, "scene": scene,
                    "id": item.id, "status": item.status,
                    "score": item.consistency_score, "seed": item.seed,
                    "model_hash": item.model_hash,
                    "payload_path": item.payload_path,
                    "label_path": item.disclosure_label_path,
                    "seconds": round(time.time() - t0, 1),
                }
                ok = item.status != "rejected" and (item.consistency_score or 0) >= threshold
                failures += 0 if ok else 1
                print(f"  [{i:02d}] {item.status:8s} "
                      f"{'PASS' if ok else 'FAIL'} score={item.consistency_score} "
                      f"seed={item.seed} ({row['seconds']}s)", flush=True)
            except PipelineError as exc:
                failures += 1
                row = {"n": i, "scene": scene, "error": str(exc)}
                print(f"  [{i:02d}] ERROR {exc}", flush=True)
            rows.append(row)
        personas_report[slug] = rows

    report["personas"] = personas_report
    out = ROOT / "content" / "samples" / "production_run.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    total = sum(len(v) for v in personas_report.values())
    print(f"\nwrote {out}")
    print(f"TOTAL {total - failures}/{total} passed threshold {threshold}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
