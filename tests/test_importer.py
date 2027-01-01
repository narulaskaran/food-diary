"""A made-up old diary with every oddity that real ones collected over several versions."""

import sqlite3
from contextlib import closing

import pytest
from food_diary import importer, times
from food_diary.services import Diary

ZONE = times.zone("America/Chicago")
TARGET = {"calories": 2000, "protein": 120, "fiber": 30}
ENTRIES = [
    # id, name, calories, protein, fiber, meal_time, source, status, diary_date
    (3, "Oatmeal", 150, 5, 4, "2026-01-05T08:00:00-06:00", "text", "complete", None),
    (4, "Soup", 220.5, 9.25, 3, "2026-01-05 12:30:00", "photo_estimate", "active", None),
    (5, "Tea", 5, 0, 0, "2026-01-05T16:00", "label", "non_tracking", None),
    (9, "Correction", -100, 0, 0, "2026-01-05T20:00:00.123456-06:00", "user_report", "planned", None),
    (10, "Late toast", 90, 3, 1, "2026-07-02T01:00:00", "text", "logged", "2026-07-01"),
    (11, "Curry", 600, 20, 8, "2026-02-01T00:30:00+05:30", "restaurant_lookup", "confirmed", None),
]
WEIGHTS = [
    (1, "2026-01-05", 181.0, "scale"),
    (2, "2026-01-05", 180.5, "scale"),
    (3, "2026-01-06 07:00:00", 180.2, "manual"),
    (4, "2026-01-06T09:00:00-06:00", 180.4, "manual"),
]


@pytest.fixture
def old(tmp_path):
    path = tmp_path / "old.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE entries (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, food_name TEXT,
                calories INTEGER, protein INTEGER, fiber INTEGER, meal_time TEXT, source_type TEXT, raw_input TEXT,
                status TEXT, diary_date TEXT);
            CREATE TABLE weight_log (id INTEGER PRIMARY KEY, logged_at TEXT, weight_lbs REAL, source TEXT);
            CREATE TABLE targets (date TEXT PRIMARY KEY, calories INTEGER, protein INTEGER, fiber INTEGER);
            CREATE TABLE tracking_days (date TEXT PRIMARY KEY, status TEXT, note TEXT, updated_at TEXT);
            INSERT INTO targets VALUES ('2026-01-05', 1800, 110, 25);
            INSERT INTO tracking_days VALUES ('2026-02-01', 'not_tracked', 'Trip', '');
        """)
        for i, name, cal, protein, fiber, when, source, status, day in ENTRIES:
            values = (i, "2026-01-05 14:00:00", name, cal, protein, fiber, when, source, None, status, day)
            db.execute(f"INSERT INTO entries VALUES ({','.join('?' * 11)})", values)
        db.executemany("INSERT INTO weight_log VALUES (?, ?, ?, ?)", WEIGHTS)
        db.commit()
    return path


def test_import_keeps_everything_that_matters(old, tmp_path):
    before = old.read_bytes()
    new = tmp_path / "new" / "food-diary.db"
    result = importer.import_legacy(old, new, ZONE, TARGET)
    assert old.read_bytes() == before
    assert (result["entries"], result["days"], result["weigh_ins"]) == (6, 3, 3)
    assert result["replaced_weigh_ins"] == [{"id": 1, "date": "2026-01-05"}]

    diary = Diary(new)
    day = diary.day("2026-01-05")
    assert (day["count"], day["calories"], day["protein"]) == (4, 275.5, 14.25)
    assert day["targets"]["calories"] == 1800
    assert [e["eaten_at"][19:] for e in day["entries"]] == ["-06:00"] * 4
    late = diary.day("2026-07-01")["entries"][0]
    assert late["eaten_at"] == "2026-07-02T01:00:00-05:00"  # summer time, and the clock time is untouched
    assert late["created_at"] == "2026-01-05T14:00:00Z"
    assert diary.day("2026-02-01")["tracking_status"] == "not_tracked"
    assert diary.day("2026-02-01")["targets"]["calories"] == 2000
    assert [w["value"] for w in diary.weights(None, 10)] == [180.5, 180.2, 180.4]
    logged = diary.log({"name": "New", "calories": 1, "protein": 0, "fiber": 0})
    assert logged["entry"]["id"] == 12


def test_a_mismatch_saves_nothing(old, tmp_path, monkeypatch):
    new = tmp_path / "food-diary.db"
    monkeypatch.setattr(importer, "with_offset", lambda text, zone: text.replace("2026-01-05", "2026-01-04"))
    with pytest.raises(SystemExit, match="2026-01-05: count differs"):
        importer.import_legacy(old, new, ZONE, TARGET)
    with closing(sqlite3.connect(new)) as db:
        assert db.execute("SELECT COUNT(*) FROM entries").fetchone() == (0,)


def test_refuses_to_import_twice(old, tmp_path):
    new = tmp_path / "food-diary.db"
    importer.import_legacy(old, new, ZONE, TARGET)
    with pytest.raises(SystemExit, match="not empty"):
        importer.import_legacy(old, new, ZONE, TARGET)


def test_reads_the_oldest_files_that_lack_later_tables(tmp_path):
    old = tmp_path / "older.db"
    with closing(sqlite3.connect(old)) as db:
        db.execute(
            "CREATE TABLE entries (id INTEGER PRIMARY KEY, created_at, food_name, calories, protein, fiber, "
            "meal_time, source_type, raw_input)"
        )
        db.execute("INSERT INTO entries VALUES (1, NULL, 'Rice', 200, 4, 1, '2026-01-01T12:00:00', NULL, NULL)")
        db.commit()
    assert importer.import_legacy(old, tmp_path / "new.db", ZONE, TARGET)["entries"] == 1
