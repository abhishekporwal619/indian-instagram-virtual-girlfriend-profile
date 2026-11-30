"""One-off backfill: normalise Windows separators in stored asset paths.

Background: content_service stored ``str(Path.relative_to(...))`` which yields
``assets\\personas\\x.png`` on Windows. The frontend builds ``/assets/<path>``, so
every thumbnail for those rows 404'd and the approval queue rendered
"file missing" for 72 of 76 pending items. The writer now uses ``.as_posix()``;
this script repairs rows written before the fix.

Idempotent. Dry-run by default; pass --apply to write.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "studio.db"
COLUMNS = ("payload_path", "disclosure_label_path", "c2pa_path")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write changes (default: report only)")
    ap.add_argument("--db", default=str(DB))
    args = ap.parse_args()

    con = sqlite3.connect(args.db)
    cur = con.cursor()
    total = 0
    for col in COLUMNS:
        cur.execute(f"SELECT id, {col} FROM contentitem WHERE {col} LIKE ?", ("%\\%",))
        rows = cur.fetchall()
        total += len(rows)
        if args.apply:
            for row_id, value in rows:
                cur.execute(
                    f"UPDATE contentitem SET {col} = ? WHERE id = ?",
                    (value.replace("\\", "/"), row_id),
                )
    if args.apply:
        con.commit()
    cur.execute("SELECT COUNT(*) FROM contentitem WHERE payload_path LIKE ?", ("%\\%",))
    remaining = cur.fetchone()[0]
    print(f"{'updated' if args.apply else 'would update'} {total} column value(s); "
          f"{remaining} backslash path(s) remain")
    return 0 if remaining == 0 or not args.apply else 1


if __name__ == "__main__":
    sys.exit(main())