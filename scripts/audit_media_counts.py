#!/usr/bin/env python3
"""Audit media counts per persona from the database."""
import sqlite3

workspace = r"C:\HERMES\indian-instagram-virtual-girlfriend-profile"
db_path = f"{workspace}/data/studio.db"

conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Get media counts per persona
cur.execute("""
    SELECT slug, COUNT(*) as image_count 
    FROM media 
    GROUP BY slug
""")
media_counts = dict(cur.fetchall())
print("Media counts per persona:")
for slug, count in media_counts.items():
    print(f"  {slug}: {count} images")

# Get personas in DB
cur.execute("SELECT slug FROM personas")
db_personas = [r[0] for r in cur.fetchall()]
print(f"\nPersonas in DB: {db_personas}")

# Check for orphan audit rows
cur.execute("""
    SELECT COUNT(*) 
    FROM audit 
    WHERE action_type = 'generation' AND NOT EXISTS (
        SELECT 1 FROM media WHERE id = audit.target_id
    )
""")
orphan_count = cur.fetchone()[0]
print(f"\nOrphan audit rows: {orphan_count}")

# Check for expired queue rows
cur.execute("""
    SELECT COUNT(*) 
    FROM queue 
    WHERE status = 'pending' AND 
          (created_at < date('now', '-1 day') OR created_at IS NULL)
""")
expired_count = cur.fetchone()[0]
print(f"Expired queue rows (pending > 1 day): {expired_count}")

conn.close()
