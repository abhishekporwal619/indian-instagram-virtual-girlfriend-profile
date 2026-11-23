#!/usr/bin/env python3
"""Audit content quality and database state."""
import os
import sqlite3
from datetime import datetime, timedelta

workspace = r"C:\HERMES\indian-instagram-virtual-girlfriend-profile"
db_path = f"{workspace}/data/studio.db"

conn = sqlite3.connect(db_path)
cur = conn.cursor()

print("=" * 60)
print(" CONTENT & DATA QUALITY AUDIT")
print("=" * 60)

# 1. Personas in DB
cur.execute("SELECT slug, status FROM persona")
personas = cur.fetchall()
print(f"\n1. PERSONAS IN DB ({len(personas)}):")
for slug, status in personas:
    print(f"   - {slug}: {status}")

# 2. Content items per persona
print(f"\n2. CONTENT ITEMS PER PERSONA:")
cur.execute("""
    SELECT p.slug, COUNT(*) as count, 
           GROUP_CONCAT(ci.status) as statuses
    FROM contentitem ci
    JOIN persona p ON ci.persona_id = p.id
    GROUP BY p.id
    ORDER BY p.id
""")
for slug, count, statuses in cur.fetchall():
    print(f"   {slug}: {count} items (statuses: {statuses})")

# 3. Check for orphan audit rows
print(f"\n3. ORPHAN AUDIT ROWS:")
cur.execute("""
    SELECT COUNT(*) 
    FROM auditlog 
    WHERE NOT EXISTS (
        SELECT 1 FROM persona WHERE id = auditlog.subject_id 
        OR subject_type IN ('persona', 'identitykit')
    )
""")
orphan_count = cur.fetchone()[0]
print(f"   Orphan audit rows: {orphan_count}")

# 4. Expired queue rows
print(f"\n4. EXPIRED QUEUE ROWS:")
now = datetime.now()
expired_threshold = now - timedelta(hours=24)
cur.execute("""
    SELECT COUNT(*), MIN(requested_at), MAX(decided_at)
    FROM approvalqueue 
    WHERE status = 'pending' 
    AND (requested_at < ? OR requested_at IS NULL)
""", (expired_threshold.isoformat(),))
expired_count, earliest, latest = cur.fetchone()
print(f"   Expired queue rows: {expired_count}")
if earliest:
    print(f"   Earliest: {earliest}")
    if latest:
        print(f"   Latest: {latest}")

# 5. Generated content distribution
print(f"\n5. GENERATED CONTENT DISTRIBUTION:")
cur.execute("""
    SELECT p.slug, ci.kind, COUNT(*) as count,
           AVG(LENGTH(ci.full_prompt)) as avg_prompt_len
    FROM contentitem ci
    JOIN persona p ON ci.persona_id = p.id
    WHERE ci.status = 'generated'
    GROUP BY p.id, ci.kind
    ORDER BY p.id, count DESC
""")
for persona_slug, kind, count, avg_len in cur.fetchall():
    print(f"   {persona_slug}, {kind}: {count} items (avg prompt len: {avg_len:.0f})")

# 6. Payload paths referenced in DB but missing on disk
print(f"\n6. MISSING PAYLOAD FILES:")
cur.execute("""
    SELECT DISTINCT payload_path
    FROM contentitem
    WHERE payload_path IS NOT NULL 
    AND payload_path != ''
""")
missing_count = 0
for row in cur.fetchall():
    payload_path = row[0]
    if payload_path and not os.path.exists(os.path.join(workspace, payload_path)):
        print(f"   MISSING: {payload_path}")
        missing_count += 1
print(f"   Total missing: {missing_count}")

# 7. System state
print(f"\n7. SYSTEM STATE:")
cur.execute("SELECT key, value FROM systemstate")
for key, value in cur.fetchall():
    print(f"   {key}: {value}")

conn.close()
print(f"\n{'=' * 60}")
print(" END OF AUDIT")
print(f"{'=' * 60}")
