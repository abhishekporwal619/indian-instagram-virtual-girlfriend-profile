#!/usr/bin/env python3
"""
Backup script for studio data and assets.
Creates timestamped backups of:
- data/studio.db (SQLite database)
- data/*.db-shm, data/*.db-wal (SQLite auxiliary files)
- assets/ (all generated content)

Usage:
    python scripts/backup_studio.py

Output:
    Backups stored in backups/ directory with timestamped names.
"""
import os
import shutil
import sqlite3
from datetime import datetime
import argparse

WORKSPACE = r"C:\HERMES\indian-instagram-virtual-girlfriend-profile"
BACKUP_DIR = os.path.join(WORKSPACE, "backups")
DATA_DIR = os.path.join(WORKSPACE, "data")
ASSETS_DIR = os.path.join(WORKSPACE, "assets")
DB_PATH = os.path.join(DATA_DIR, "studio.db")


def ensure_backup_dir():
    """Create backup directory if it doesn't exist."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    print(f"Backup directory: {BACKUP_DIR}")


def backup_database():
    """Backup the SQLite database including WAL mode files."""
    if not os.path.exists(DB_PATH):
        print(f"Database not found: {DB_PATH}")
        return None
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(BACKUP_DIR, f"studio_{timestamp}.db")
    
    # Create backup of database
    shutil.copy2(DB_PATH, backup_path)
    print(f"Backed up database: {backup_path}")
    
    # Backup WAL and SHM files if they exist
    wal_path = DB_PATH + "-wal"
    shm_path = DB_PATH + "-shm"
    
    if os.path.exists(wal_path):
        shutil.copy2(wal_path, backup_path + "-wal")
        print(f"Backed up WAL file: {backup_path}-wal")
    
    if os.path.exists(shm_path):
        shutil.copy2(shm_path, backup_path + "-shm")
        print(f"Backed up SHM file: {backup_path}-shm")
    
    return backup_path


def backup_assets():
    """
    Backup assets directory (excluding .gitkeep and generated directories).
    Only backs up personas directory structure.
    """
    if not os.path.exists(ASSETS_DIR):
        print(f"Assets directory not found: {ASSETS_DIR}")
        return None
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    assets_backup_path = os.path.join(BACKUP_DIR, f"assets_{timestamp}")
    
    # Create backup directory
    os.makedirs(assets_backup_path, exist_ok=True)
    print(f"Assets backup directory: {assets_backup_path}")
    
    # Only backup personas directory (not generated content)
    personas_dir = os.path.join(ASSETS_DIR, "personas")
    if os.path.exists(personas_dir):
        # Copy each persona's non-generated files
        for persona in sorted(os.listdir(personas_dir)):
            persona_path = os.path.join(personas_dir, persona)
            if os.path.isdir(persona_path):
                persona_backup = os.path.join(assets_backup_path, persona)
                os.makedirs(persona_backup, exist_ok=True)
                
                # Copy non-generated files (skip 'generated' directory)
                for item in sorted(os.listdir(persona_path)):
                    item_path = os.path.join(persona_path, item)
                    if os.path.isdir(item_path) and item != "generated":
                        shutil.copytree(item_path, os.path.join(persona_backup, item))
                    elif os.path.isfile(item_path):
                        shutil.copy2(item_path, os.path.join(persona_backup, item))
        
        print(f"Backed up {len(os.listdir(personas_dir))} personas")
    
    return assets_backup_path


def main():
    parser = argparse.ArgumentParser(description="Backup studio data and assets")
    parser.add_argument("--db-only", action="store_true", help="Backup only database")
    parser.add_argument("--assets-only", action="store_true", help="Backup only assets")
    parser.add_argument("--clean", action="store_true", help="Remove backups older than 7 days")
    
    args = parser.parse_args()
    
    ensure_backup_dir()
    
    if args.db_only:
        backup_database()
    elif args.assets_only:
        backup_assets()
    else:
        db_backup = backup_database()
        assets_backup = backup_assets()
        if db_backup:
            print(f"\nDatabase backup completed: {db_backup}")
        if assets_backup:
            print(f"Assets backup completed: {assets_backup}")
    
    if args.clean:
        print("\nCleaning old backups (older than 7 days)...")
        seven_days_ago = datetime.now() - __import__('datetime').timedelta(days=7)
        for backup_file in os.listdir(BACKUP_DIR):
            file_path = os.path.join(BACKUP_DIR, backup_file)
            if os.path.isfile(file_path):
                file_mtime = datetime.fromtimestamp(os.path.getmtime(file_path))
                if file_mtime < seven_days_ago:
                    os.remove(file_path)
                    print(f"  Removed: {backup_file}")
        print("Cleanup complete")


if __name__ == "__main__":
    main()
