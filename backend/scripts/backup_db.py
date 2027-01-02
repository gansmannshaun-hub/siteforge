"""Make a consistent backup copy of the SiteForge SQLite database.

Run it by hand or from a scheduled job:

  cd backend
  DB_PATH=/data/siteforge.db BACKUP_DIR=/data/backups \
    .venv/bin/python scripts/backup_db.py

The web app also does this once a day when BACKUP_ENABLED=1 (render.yaml
sets that). The copy is checked with SQLite integrity_check. The newest
BACKUP_KEEP backups are kept (default 14). Copy the backup folder to storage
outside the server so a lost disk does not lose the backups too.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import backup  # noqa: E402


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    db_path = Path(os.environ.get("DB_PATH") or str(root / "siteforge.db"))
    try:
        result = backup.make_backup(db_path)
    except (FileNotFoundError, RuntimeError) as exc:
        print(str(exc))
        return 1
    print(
        f"Backup written: {result['path']} (integrity {result['integrity']}, "
        f"{result['kept']} copies kept)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
