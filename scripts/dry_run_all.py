#!/usr/bin/env python3
"""M3 acceptance: end-to-end dry run for every persona.

For each persona this takes the best-scoring pending draft, approves it (as the human user),
then calls the real publisher. Because ``STUDIO_DRY_RUN=true`` (the default) the publisher builds
the exact Graph API payload, writes it to the audit log, and **sends nothing**.

Run from the repo root:

    .venv/Scripts/python.exe scripts/dry_run_all.py

Exit code is 0 only if all three personas produced a logged dry-run payload with ``sent=False``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlmodel import Session, select  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.models import AccountCredential, ApprovalQueue, ContentItem, Persona  # noqa: E402
from app.services import approval as approval_svc  # noqa: E402
from app.services import publisher as publisher_svc  # noqa: E402


def _best_pending(session: Session, persona_id: str) -> ContentItem | None:
    """Highest-consistency draft still waiting for a decision."""
    rows = session.exec(
        select(ContentItem, ApprovalQueue)
        .join(ApprovalQueue, ApprovalQueue.content_item_id == ContentItem.id)
        .where(ContentItem.persona_id == persona_id)
        .where(ApprovalQueue.status == "pending")
    ).all()
    items = [r[0] for r in rows]
    items.sort(key=lambda i: (i.consistency_score or 0.0), reverse=True)
    return items[0] if items else None


def main() -> int:
    engine = get_engine()
    report: dict[str, dict] = {}
    failures: list[str] = []

    with Session(engine) as session:
        personas = session.exec(select(Persona).where(Persona.status == "active")).all()

        for persona in personas:
            print(f"\n=== {persona.slug} ({persona.display_name}) ===")
            item = _best_pending(session, persona.id)
            if item is None:
                print("  no pending draft — skipping")
                failures.append(f"{persona.slug}: no pending draft")
                continue

            cred = session.exec(
                select(AccountCredential).where(AccountCredential.persona_id == persona.id)
            ).first()
            if cred is None:
                print("  no credential — cannot dry-run publish")
                failures.append(f"{persona.slug}: no AccountCredential")
                continue

            # Human gate: approve as the user, exactly as the dashboard does.
            item = approval_svc.decide(session, item.id, "approve",
                                       note="M3 end-to-end dry run", actor="user")
            session.commit()
            print(f"  approved {item.id} (score {(item.consistency_score or 0.0):.3f})")

            result = publisher_svc.publish(session, item.id, actor="user")
            session.commit()

            sent = result.get("sent")
            payload = result.get("payload", {})
            print(f"  mode={result['mode']}  sent={sent}")
            print(f"  caption: {(payload.get('caption') or '')[:100]!r}")
            print(f"  disclosure flag: {payload.get('disclosure')}")

            report[persona.slug] = {
                "content_item_id": item.id,
                "mode": result["mode"],
                "sent": sent,
                "disclosure": payload.get("disclosure"),
                "caption": payload.get("caption"),
                "media_type": payload.get("media_type"),
                "image_url": payload.get("image_url"),
            }
            if sent is not False:
                failures.append(f"{persona.slug}: dry run reported sent={sent!r}")

    out = ROOT / "content" / "samples" / "dry_run_all.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"personas": report, "failures": failures}, indent=2), encoding="utf-8")

    print("\n" + "=" * 62)
    print(f"  personas dry-run: {len(report)}/{len(personas)}   failures: {len(failures)}")
    print(f"  report: {out}")
    print("=" * 62)
    if failures:
        for f in failures:
            print(f"  FAIL {f}")
        return 1
    print("  RESULT: PASS — payloads logged, nothing sent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
