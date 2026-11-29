#!/usr/bin/env python3
"""Import on-disk canonical reference sheets into the live IdentityKit rows (R4).

The renderer wrote four verified sheets and a 12-shot matrix per persona to
``assets/personas/<slug>/``, but the seeded DB still has ``canonical_refs = {}``.
This script is the one-way disk -> DB bridge; it normalises the Windows paths,
verifies each file exists, audits every change, and is safe to run twice.

Usage:
    PYTHONPATH=. .venv/Scripts/python.exe scripts/sync_canonical_refs.py
    PYTHONPATH=. .venv/Scripts/python.exe scripts/sync_canonical_refs.py --persona ananya-iyer
    PYTHONPATH=. .venv/Scripts/python.exe scripts/sync_canonical_refs.py --force
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlmodel import Session, select  # noqa: E402

from app.config import PROJECT_ROOT, get_settings  # noqa: E402
from app.db import get_engine, init_db  # noqa: E402
from app.models import Persona  # noqa: E402
from app.services.identity_refs import import_kit_refs  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--persona", help="only import this persona slug")
    ap.add_argument("--force", action="store_true",
                    help="replace a different non-empty DB ref set")
    args = ap.parse_args()

    init_db()
    with Session(get_engine()) as session:
        slugs = [p.slug for p in session.exec(select(Persona)).all()
                 if p.status == "active"]
        if args.persona:
            slugs = [s for s in slugs if s == args.persona]
        if not slugs:
            print("no active personas to import")
            return 1

        results = [import_kit_refs(session, slug, root=PROJECT_ROOT, force=args.force)
                   for slug in slugs]
        changed = [r for r in results if r["status"] == "imported"]
        if changed:
            db_path = Path(get_settings().db_path)
            if db_path.exists():
                shutil.copy2(db_path, db_path.with_suffix(".db.bak-canonical-refs"))
                print(f"backup: {db_path.with_suffix('.db.bak-canonical-refs').name}")
            session.commit()
        for r in results:
            views = ", ".join(Path(v).name for v in r["views"]) or "-"
            print(f"{r['persona']}: {r['status']} [{views}] {r['reason']}")
        print(f"{len(changed)} imported, {len(results) - len(changed)} unchanged/skipped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
