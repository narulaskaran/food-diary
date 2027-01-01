"""The database file: connections, migrations and backups."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

KEEP_BACKUPS = 14

# Append only. Each one runs once, in its own transaction; PRAGMA user_version records how many have run.
MIGRATIONS = [
    """
    CREATE TABLE entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        calories REAL NOT NULL,
        protein REAL NOT NULL,
        fiber REAL NOT NULL,
        eaten_at TEXT NOT NULL,
        diary_date TEXT CHECK (diary_date IS NULL OR diary_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        -- The one place that decides which day an entry counts toward.
        day TEXT GENERATED ALWAYS AS (COALESCE(diary_date, substr(eaten_at, 1, 10))) STORED,
        source TEXT NOT NULL,
        is_estimate INTEGER NOT NULL,
        raw_input TEXT,
        request_id TEXT UNIQUE,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT
    );
    CREATE INDEX entries_by_day ON entries (day);
    -- Everything except restore and request_id retries reads this view, never the table.
    CREATE VIEW live_entries AS SELECT * FROM entries WHERE deleted_at IS NULL;

    CREATE TABLE weights (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        value REAL NOT NULL,
        unit TEXT NOT NULL CHECK (unit IN ('lb', 'kg')),
        measured_at TEXT NOT NULL,
        source TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (source, measured_at)
    );
    CREATE TABLE target_defaults (
        effective_from TEXT PRIMARY KEY, calories REAL NOT NULL, protein REAL NOT NULL, fiber REAL NOT NULL
    );
    CREATE TABLE target_overrides (
        day TEXT PRIMARY KEY, calories REAL NOT NULL, protein REAL NOT NULL, fiber REAL NOT NULL
    );
    CREATE TABLE day_status (day TEXT PRIMARY KEY, tracked INTEGER NOT NULL, note TEXT);
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
]


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(path, timeout=15, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        yield db


@contextmanager
def transaction(path: Path) -> Iterator[sqlite3.Connection]:
    """A write. It takes the lock up front, so checks inside it cannot race with another writer."""
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")


def prepare(path: Path) -> None:
    """Create the database or bring it up to date, with a backup before changing an existing one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        db.execute("PRAGMA journal_mode = WAL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise SystemExit(f"{path.name} was written by a newer Food Diary. Update the app, or restore an older backup.")
    if 0 < version < len(MIGRATIONS):
        backup(path, f"before-migration-{version + 1}-{datetime.now(UTC):%Y%m%dT%H%M%S}")
    for number, script in enumerate(MIGRATIONS[version:], version + 1):
        with connect(path) as db:
            try:
                db.executescript(f"BEGIN IMMEDIATE; {script}; PRAGMA user_version = {number}; COMMIT;")
            except sqlite3.Error:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise


def backup(path: Path, name: str) -> Path:
    """Copy the live database with SQLite's own backup, which is safe while it is being written to."""
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{name}.db"
    partial = target.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    with connect(path) as source, closing(sqlite3.connect(partial)) as copy:
        source.backup(copy)
        copy.execute("PRAGMA journal_mode = DELETE")
    partial.replace(target)
    return target


def daily_backup(path: Path) -> Path | None:
    name = f"daily-{datetime.now(UTC):%Y-%m-%d}"
    folder = path.parent / "backups"
    if (folder / f"{name}.db").exists():
        return None
    made = backup(path, name)
    for old in sorted(folder.glob("daily-*.db"))[:-KEEP_BACKUPS]:
        old.unlink()
    return made
