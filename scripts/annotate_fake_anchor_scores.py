#!/usr/bin/env python3
"""Annotate the 4 fabricated `consistency_score = 1.0` rows (CTO risk R2).

`content_service.py` used to write `last_score = 1.0` when a persona had no
canonical reference sheet ("first-run anchor"). Nothing was measured, but every
downstream consumer — `/api/metrics`, the approval gate — read it as a real 1.0.

The code path now records the score as unmeasured (D5). This script repairs the
historical rows that carry the fabricated value:

  * `consistency_score` -> NULL, with `detail["consistency"] = "unscored_no_reference"`
  * one `metrics_correction` audit row per item naming the old value

Idempotent: rows whose `detail.consistency` is already `unscored_no_reference`
are skipped. A backup copy of the DB is written next to it before any change.

Usage:
    PYTHONPATH=. .venv/Scripts/python.exe scripts/annotate_fake_anchor_scores.py --dry-run
    PYTHONPATH=. .venv/Scripts/python.exe scripts/annotate_fake_anchor_scores.py
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlmodel import Session, select  # noqa: E402

from app.audit import append_audit  # noqa: E402
from app.db import get_engine  # noqa: E402
from app.models import ContentItem  # noqa: E402

SUSPECT_SCORE = 1.0
MARK = "unscored_no_reference"


def _is_suspect(item: ContentItem) -> bool:
    """A 1.0 with no provenance is the fabricated first-run anchor."""
    if item.consistency_score is None:
        return False
    if (item.detail or {}).get("consistency") == MARK:
        return False
    return float(item.consistency_score) == SUSPECT_SCORE


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="print, change nothing")
    ap.add_argument("--db", default=None, help="path to studio.db (default: app setting)")
    args = ap.parse_args()

    engine = get_engine()
    db_path = Path(args.db) if args.db else Path(engine.url.database)

    with Session(engine) as session:
        suspects = [i for i in session.exec(select(ContentItem)).all() if _is_suspect(i)]
        if not suspects:
            print("nothing to do: no fabricated 1.0 rows")
            return 0

        print(f"{len(suspects)} fabricated 1.0 row(s) in {db_path}")
        for item in suspects:
            print(f"  {item.id}  {item.kind:8s} {item.status:9s} "
                  f"score={item.consistency_score} created={item.created_at}")

        if args.dry_run:
            print("--dry-run: no changes written")
            return 0

        backup = db_path.with_suffix(db_path.suffix + ".pre-anchor-fix.bak")
        shutil.copy2(db_path, backup)
        print(f"backup: {backup}")

        for item in suspects:
            old = item.consistency_score
            item.consistency_score = None
            item.detail = {**(item.detail or {}), "consistency": MARK}
            session.add(item)
            append_audit(
                session,
                actor="system",
                action="metrics_correction",
                subject_type="content_item",
                subject_id=item.id,
                payload={"field": "consistency_score", "from": old, "to": None,
                         "reason": "fabricated first-run anchor (no canonical reference)"},
                detail={"source": "scripts/annotate_fake_anchor_scores.py",
                        "at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
            )
        session.commit()
        print(f"annotated {len(suspects)} item(s); score set to NULL, audit rows appended")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())