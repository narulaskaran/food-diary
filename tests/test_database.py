import sqlite3
from contextlib import closing

import pytest
from food_diary import db


def test_backup_is_a_complete_copy_of_a_live_database(api, log, diary):
    log()
    made = db.daily_backup(diary.path)
    assert made and db.daily_backup(diary.path) is None
    with closing(sqlite3.connect(made)) as copy:
        assert copy.execute("SELECT COUNT(*) FROM entries").fetchone() == (1,)
        assert copy.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_old_daily_backups_are_removed_but_others_stay(api, diary):
    folder = diary.path.parent / "backups"
    folder.mkdir()
    for number in range(1, 21):
        (folder / f"daily-2020-01-{number:02}.db").touch()
    (folder / "before-migration-2.db").touch()
    db.daily_backup(diary.path)
    assert len(list(folder.glob("daily-*.db"))) == db.KEEP_BACKUPS
    assert (folder / "before-migration-2.db").exists()


def test_a_failed_migration_changes_nothing_and_leaves_a_backup(api, log, diary, monkeypatch):
    log()
    monkeypatch.setattr(db, "MIGRATIONS", [*db.MIGRATIONS, "DROP TABLE weights; CREATE TABLE oops (;"])
    with pytest.raises(sqlite3.Error):
        db.prepare(diary.path)
    with db.connect(diary.path) as live:
        assert live.execute("PRAGMA user_version").fetchone()[0] == 1
        assert live.execute("SELECT COUNT(*) FROM weights").fetchone()[0] == 0
    assert list((diary.path.parent / "backups").glob("before-migration-2-*.db"))


def test_refuses_a_database_from_a_newer_version(api, diary):
    with db.connect(diary.path) as live:
        live.execute("PRAGMA user_version = 99")
    with pytest.raises(SystemExit, match="newer"):
        db.prepare(diary.path)
