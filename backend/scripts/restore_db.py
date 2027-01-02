"""Restore the SiteForge SQLite database from a backup copy.

Stop the web server first, then run:

  cd backend
  DB_PATH=/data/siteforge.db .venv/bin/python scripts/restore_db.py \
    /data/backups/siteforge-20270102-030000.db

Use --latest to pick the newest copy in BACKUP_DIR. The current database is
saved as <name>.before-restore-<stamp>.db in the same folder, so a wrong
restore can be undone. The backup is checked before and after the restore.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import backup  # noqa: E402


def latest_backup(db_path: Path) -> Path:
    folder = Path(os.environ.get("BACKUP_DIR") or str(db_path.parent / "backups"))
    files = sorted(folder.glob("siteforge-*.db"))
    if not files:
        raise FileNotFoundError(f"No backups found in {folder}")
    return files[-1]


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parents[1]
    db_path = Path(os.environ.get("DB_PATH") or str(root / "siteforge.db"))
    if len(argv) != 2 or argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if len(argv) == 2 else 2
    try:
        source = latest_backup(db_path) if argv[1] == "--latest" else Path(argv[1])
        result = backup.restore_backup(source, db_path)
    except (FileNotFoundError, RuntimeError) as exc:
        print(str(exc))
        return 1
    print(
        f"Restored {result['restored']} from {result['from']} "
        f"(integrity {result['integrity']})"
    )
    if result["safety_copy"]:
        print(f"The old database was saved as {result['safety_copy']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
