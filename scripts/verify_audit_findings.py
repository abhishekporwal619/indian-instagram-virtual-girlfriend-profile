#!/usr/bin/env python3
"""Verify audit chain findings."""

import sqlite3
from pathlib import Path

db_path = Path('C:/HERMES/indian-instagram-virtual-girlfriend-profile/data/studio.db')
conn = sqlite3.connect(str(db_path))
cur = conn.cursor()

print("=" * 80)
print("FINDING 2: Empty subject_id in score/safety/reject audit rows")
print("=" * 80)
cur.execute("""
    SELECT action, COUNT(*), COUNT(CASE WHEN subject_id = '' THEN 1 END) as empty_count
    FROM auditlog
    WHERE action IN ('score', 'safety', 'reject')
    GROUP BY action
""")
for row in cur.fetchall():
    print(f"  {row}")

print("\n" + "=" * 80)
print("FINDING 3: c2pa_path population")
print("=" * 80)
cur.execute("""
    SELECT COUNT(*), COUNT(CASE WHEN c2pa_path = '' THEN 1 END) as empty_count
    FROM auditlog
    WHERE action IN ('generate', 'safety', 'score', 'label', 'reject')
""")
for row in cur.fetchall():
    print(f"  {row}")

print("\n" + "=" * 80)
print("FINDING 4: Sample payload_path values (last 80 rows)")
print("=" * 80)
cur.execute("""
    SELECT payload_path, subject_id, action FROM auditlog
    WHERE action IN ('generate', 'safety', 'score', 'label', 'reject')
    ORDER BY id DESC
    LIMIT 80
""")
missing = []
for row in cur.fetchall():
    path, subj, act = row
    if path and not Path(path).exists():
        missing.append((path, subj, act))
        print(f"  MISSING: {path[:60]}... subj={subj!r} action={act}")
print(f"\n  Total missing: {len(missing)}")

print("\n" + "=" * 80)
print("Recent audit rows (last 10)")
print("=" * 80)
cur.execute("SELECT id, actor, action, subject_type, subject_id, prev_row_hash, row_hash FROM auditlog ORDER BY id DESC LIMIT 10")
for row in cur.fetchall():
    print(f"  {row}")

conn.close()
