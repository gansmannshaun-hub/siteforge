"""Database backup, rotation, and restore tests."""
import sqlite3

import pytest

import backup


def _make_db(path):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
    conn.execute("INSERT INTO notes (body) VALUES ('keep me')")
    conn.commit()
    conn.close()


def test_backup_restore_roundtrip(tmp_path, monkeypatch):
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    monkeypatch.setenv("BACKUP_KEEP", "14")
    db = tmp_path / "siteforge.db"
    _make_db(db)

    result = backup.make_backup(db)
    assert result["integrity"] == "ok"
    assert result["kept"] == 1
    assert result["removed"] == []
    assert result["bytes"] > 0

    # Empty the live database, as a bad deploy or a bad edit might do.
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM notes")
    conn.commit()
    conn.close()

    restored = backup.restore_backup(result["path"], db)
    assert restored["integrity"] == "ok"
    assert restored["safety_copy"]

    conn = sqlite3.connect(db)
    assert conn.execute("SELECT body FROM notes").fetchall() == [("keep me",)]
    conn.close()

    # The safety copy keeps the state before the restore.
    conn = sqlite3.connect(restored["safety_copy"])
    assert conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 0
    conn.close()


def test_backup_rotation_keeps_newest(tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    db = tmp_path / "siteforge.db"
    _make_db(db)

    paths = [backup.make_backup(db, keep=2)["path"] for _ in range(3)]
    files = sorted((tmp_path / "backups").glob("siteforge-*.db"))
    assert len(files) == 2
    assert str(files[-1]) == paths[-1]
    assert paths[0] not in [str(f) for f in files]


def test_bad_backup_is_refused(tmp_path):
    db = tmp_path / "siteforge.db"
    _make_db(db)
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database at all")

    with pytest.raises(RuntimeError):
        backup.restore_backup(junk, db)

    conn = sqlite3.connect(db)
    assert conn.execute("SELECT body FROM notes").fetchone()[0] == "keep me"
    conn.close()


def test_scheduled_backup_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("BACKUP_ENABLED", raising=False)
    db = tmp_path / "siteforge.db"
    _make_db(db)

    assert backup.run_scheduled_backup(db) is None
    assert not (tmp_path / "backups").exists()

    monkeypatch.setenv("BACKUP_ENABLED", "1")
    out = backup.run_scheduled_backup(db)
    assert out and out["integrity"] == "ok"
    assert (tmp_path / "backups").is_dir()
