"""Provenance integrity helpers (docs/AUDIT_CHAIN_REVIEW.md findings #3 and #4).

Two jobs:

* ``dangling_payloads`` / ``provenance_report`` — read-only checks. A ``ContentItem.payload_path``
  that no longer resolves on disk is reported, never deleted: the row is audit history.
* ``backfill_c2pa`` — one-off repair for items created before the pipeline recorded its
  ``.c2pa.json`` sidecar. Resolves each image's ``_labeled.png`` to its sibling sidecar.

Run the backfill with::

    cd backend && ../.venv/Scripts/python.exe -m app.services.provenance --backfill
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from sqlmodel import Session, select

from ..config import get_settings
from ..models import ContentItem
from .labeling import sidecar_path_for

log = logging.getLogger("studio")


def _project_root() -> Path:
    """``payload_path``/``c2pa_path`` are stored relative to the project root (assets_dir.parent)."""
    return get_settings().assets_dir.parent


def resolve_payload(rel_path: str) -> Path | None:
    """Resolve a stored payload path to an absolute path, or None when it is unusable."""
    if not rel_path:
        return None
    p = Path(rel_path)
    if not p.is_absolute():
        p = _project_root() / rel_path
    return p


def dangling_payloads(session: Session) -> list[dict]:
    """Image items whose payload file is missing on disk. Rows are kept as audit history."""
    out: list[dict] = []
    for item in session.exec(select(ContentItem)).all():
        if item.kind != "image" or not item.payload_path:
            continue
        path = resolve_payload(item.payload_path)
        if path is None or not path.exists():
            out.append({"content_item_id": item.id, "payload_path": item.payload_path,
                        "status": item.status})
    return out


def backfill_c2pa(session: Session, *, commit: bool = False) -> dict:
    """Populate empty ``c2pa_path`` values from each image's sibling ``.c2pa.json``.

    Returns a report; nothing is deleted. ``commit=True`` persists the repaired rows.
    """
    repaired = 0
    unresolvable = 0
    for item in session.exec(select(ContentItem)).all():
        if item.kind != "image" or item.c2pa_path:
            continue
        payload = resolve_payload(item.payload_path)
        sidecar = sidecar_path_for(payload) if payload is not None else None
        if sidecar is not None and sidecar.exists():
            item.c2pa_path = sidecar.relative_to(_project_root()).as_posix()
            session.add(item)
            repaired += 1
        else:
            unresolvable += 1
    if commit and repaired:
        session.commit()
    return {"repaired": repaired, "unresolvable": unresolvable}


def provenance_report(session: Session) -> dict:
    """Startup summary: dangling payloads plus image items still missing a sidecar path."""
    dangling = dangling_payloads(session)
    missing_sidecar = sum(
        1 for i in session.exec(select(ContentItem)).all()
        if i.kind == "image" and not i.c2pa_path
    )
    return {
        "dangling_payloads": dangling,
        "dangling_count": len(dangling),
        "missing_c2pa_path": missing_sidecar,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Provenance backfill/report")
    parser.add_argument("--backfill", action="store_true",
                        help="populate empty c2pa_path values from sibling .c2pa.json files")
    parser.add_argument("--dry-run", action="store_true",
                        help="report what the backfill would change without writing")
    args = parser.parse_args()

    from ..db import get_engine  # local import: db initialises the engine on first use

    with Session(get_engine()) as session:
        report = provenance_report(session)
        print(f"dangling payloads: {report['dangling_count']}")
        for d in report["dangling_payloads"]:
            print(f"  - {d['content_item_id']} {d['payload_path']} ({d['status']})")
        print(f"image items missing c2pa_path: {report['missing_c2pa_path']}")
        if args.backfill:
            result = backfill_c2pa(session, commit=not args.dry_run)
            print(f"backfill: repaired={result['repaired']} unresolvable={result['unresolvable']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
