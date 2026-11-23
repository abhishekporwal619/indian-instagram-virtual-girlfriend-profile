#!/usr/bin/env python3
"""Inspect database schema and tables."""
import sqlite3

workspace = r"C:\HERMES\indian-instagram-virtual-girlfriend-profile"
db_path = f"{workspace}/data/studio.db"

conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Get all tables
cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [r[0] for r in cur.fetchall()]
print("Tables:", tables)

# Get schema for each table
for table in tables:
    print(f"\n=== {table} ===")
    cur.execute(f"PRAGMA table_info({table})")
    columns = cur.fetchall()
    for col in columns[:10]:  # Show first 10 columns
        print(f"  {col[1]} ({col[2]})")
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    count = cur.fetchone()[0]
    print(f"  Row count: {count}")

conn.close()
