"""Make a consistent backup copy of the SiteForge SQLite database.

Run it from cron or a scheduled job:

  cd backend
  DB_PATH=/data/siteforge.db BACKUP_DIR=/data/backups \
    .venv/bin/python scripts/backup_db.py

The copy is checked with SQLite integrity_check. The newest BACKUP_KEEP
backups are kept (default 14). Copy the backup folder to storage outside
the server so a lost disk does not lose the backups too.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    db_path = Path(os.environ.get("DB_PATH") or str(root / "siteforge.db"))
    if not db_path.is_file():
        print(f"Database not found: {db_path}")
        return 1
    backup_dir = Path(os.environ.get("BACKUP_DIR") or str(db_path.parent / "backups"))
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"siteforge-{stamp}.db"

    source = sqlite3.connect(db_path)
    dest = sqlite3.connect(target)
    try:
        source.backup(dest)
    finally:
        dest.close()
        source.close()

    check = sqlite3.connect(target)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if result != "ok":
        print(f"Backup failed the integrity check: {result}")
        return 1

    try:
        keep = max(1, int(os.environ.get("BACKUP_KEEP", "14")))
    except ValueError:
        keep = 14
    files = sorted(backup_dir.glob("siteforge-*.db"))
    for old in files[:-keep]:
        old.unlink()
    print(f"Backup written: {target} (integrity ok)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
