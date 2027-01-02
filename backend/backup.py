"""Database backups for SiteForge.

The app can make one backup copy of the SQLite database each day. Render cron
jobs cannot mount the persistent disk, so the copy runs inside the web
service. Turn it on with BACKUP_ENABLED=1 (render.yaml sets it).

Env:
  BACKUP_ENABLED   1 to make a daily backup copy (default off)
  BACKUP_DIR       folder for the copies (default: <db folder>/backups)
  BACKUP_HOUR_UTC  hour of the day to run (default 3)
  BACKUP_KEEP      number of copies to keep (default 14)

Each copy is a consistent SQLite snapshot. It is checked with
integrity_check. Copy the backup folder to storage outside the server too,
so a lost disk does not lose the backups.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import observability


def _flag(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes")


def backup_enabled() -> bool:
    return _flag("BACKUP_ENABLED")


def backup_hour_utc() -> int:
    try:
        return max(0, min(23, int(os.environ.get("BACKUP_HOUR_UTC", "3"))))
    except ValueError:
        return 3


def backup_keep() -> int:
    try:
        return max(1, int(os.environ.get("BACKUP_KEEP", "14")))
    except ValueError:
        return 14


def _stamp() -> str:
    # Microseconds keep backup names in time order, even for quick back-to-back copies.
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")


def _integrity(db_file: Path) -> str:
    try:
        conn = sqlite3.connect(db_file)
        try:
            return str(conn.execute("PRAGMA integrity_check").fetchone()[0])
        finally:
            conn.close()
    except sqlite3.DatabaseError as exc:
        return f"not a database: {exc}"


def make_backup(
    db_path: Path | str,
    backup_dir: Path | str | None = None,
    keep: Optional[int] = None,
) -> dict[str, Any]:
    """Write one checked backup copy and remove the oldest extra copies."""
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}")
    folder = Path(
        backup_dir
        or os.environ.get("BACKUP_DIR")
        or str(db_path.parent / "backups")
    )
    folder.mkdir(parents=True, exist_ok=True)
    stamp = _stamp()
    target = folder / f"siteforge-{stamp}.db"
    n = 1
    while target.exists():
        target = folder / f"siteforge-{stamp}-{n}.db"
        n += 1

    source = sqlite3.connect(db_path)
    dest = sqlite3.connect(target)
    try:
        source.backup(dest)
    finally:
        dest.close()
        source.close()

    result = _integrity(target)
    if result != "ok":
        target.unlink(missing_ok=True)
        raise RuntimeError(f"Backup failed the integrity check: {result}")

    limit = keep if keep is not None else backup_keep()
    limit = max(1, int(limit))
    files = sorted(folder.glob("siteforge-*.db"))
    removed: list[str] = []
    for old in files[:-limit]:
        old.unlink(missing_ok=True)
        removed.append(old.name)
    return {
        "path": str(target),
        "bytes": target.stat().st_size,
        "integrity": result,
        "kept": len(sorted(folder.glob("siteforge-*.db"))),
        "removed": removed,
    }


def restore_backup(backup_path: Path | str, db_path: Path | str) -> dict[str, Any]:
    """Replace the database with a backup copy.

    The current database is saved first as <name>.before-restore-<stamp>.db,
    so a wrong restore can be undone. Stop the web server before a restore.
    """
    backup_path = Path(backup_path)
    db_path = Path(db_path)
    if not backup_path.is_file():
        raise FileNotFoundError(f"Backup not found: {backup_path}")
    result = _integrity(backup_path)
    if result != "ok":
        raise RuntimeError(f"Backup failed the integrity check: {result}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    safety: Optional[str] = None
    if db_path.is_file():
        safety_path = db_path.with_name(
            f"{db_path.stem}.before-restore-{_stamp()}{db_path.suffix or '.db'}"
        )
        current = sqlite3.connect(db_path)
        copy = sqlite3.connect(safety_path)
        try:
            current.backup(copy)
        finally:
            copy.close()
            current.close()
        safety = str(safety_path)

    source = sqlite3.connect(backup_path)
    dest = sqlite3.connect(db_path)
    try:
        source.backup(dest)
    finally:
        dest.close()
        source.close()
    fresh = _integrity(db_path)
    if fresh != "ok":
        raise RuntimeError(f"Restored database failed the integrity check: {fresh}")
    return {
        "restored": str(db_path),
        "from": str(backup_path),
        "safety_copy": safety,
        "integrity": fresh,
    }


def run_scheduled_backup(db_path: Path | str) -> Optional[dict[str, Any]]:
    """Make one backup if backups are on. Errors go to the error log."""
    if not backup_enabled():
        return None
    try:
        result = make_backup(db_path)
    except Exception as exc:  # noqa: BLE001 - a backup error must not stop the app
        observability.log_error("Database backup failed", error=str(exc)[:300])
        observability.report_exception(exc, "Database backup failed")
        return None
    return result


_scheduler_task: Optional[asyncio.Task] = None


async def _scheduler_loop(db_path: Path) -> None:
    last_run_day: Optional[str] = None
    while True:
        try:
            now = datetime.now(timezone.utc)
            today = now.date().isoformat()
            if (
                backup_enabled()
                and now.hour == backup_hour_utc()
                and last_run_day != today
            ):
                last_run_day = today
                await asyncio.to_thread(run_scheduled_backup, db_path)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(60)


def start_backup_scheduler(db_path: Path | str) -> None:
    global _scheduler_task
    if _scheduler_task and not _scheduler_task.done():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _scheduler_task = loop.create_task(_scheduler_loop(Path(db_path)))


def stop_backup_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task:
        _scheduler_task.cancel()
        _scheduler_task = None
