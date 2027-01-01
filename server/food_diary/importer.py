"""One-time import of a diary from the older app, which shared its SQLite file with an agent.

The old file is only ever read. The result is compared with it day by day before anything is saved.
"""

import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import calc, times
from .db import prepare, transaction

MACROS = ("calories", "protein", "fiber")


def rows(db: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    """Every row of a table, or nothing when an older version of the app never made it."""
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
    return [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid")] if exists else []  # noqa: S608


def with_offset(text: str, zone: ZoneInfo) -> str:
    """Tidy an old time. The clock time and the date never change; only a missing offset is filled in."""
    text = text.strip()
    if times.DAY.fullmatch(text):
        return text
    when = datetime.fromisoformat(text).replace(microsecond=0)
    return times.stamp(when if when.tzinfo else when.replace(tzinfo=zone))


def created(text: str | None, fallback: str) -> str:
    """The old app wrote creation times in UTC, without saying so."""
    return times.utc_stamp(datetime.fromisoformat(f"{text}+00:00")) if text and len(text) == 19 else fallback


def old_day(entry: dict[str, Any]) -> str:
    return entry.get("diary_date") or entry["meal_time"][:10]


def import_legacy(old: Path, new: Path, zone: ZoneInfo, target: dict[str, float]) -> dict[str, Any]:
    if not old.is_file():
        raise SystemExit(f"There is no file at {old}.")
    with closing(sqlite3.connect(f"{old.resolve().as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")  # one consistent view, even if something is still writing
        entries, weights = rows(db, "entries"), rows(db, "weight_log")
        overrides, statuses = rows(db, "targets"), rows(db, "tracking_days")
    if not entries:
        raise SystemExit("That file has no entries to import.")

    prepare(new)
    now = times.utc_stamp(datetime.now(UTC))
    first_day = min([old_day(e) for e in entries] + [t["date"] for t in overrides])
    dropped: list[dict[str, Any]] = []
    with transaction(new) as db:
        if db.execute("SELECT 1 FROM entries UNION SELECT 1 FROM weights UNION SELECT 1 FROM settings").fetchone():
            raise SystemExit("The new diary is not empty. Import into a fresh one.")
        for e in entries:
            source = e["source_type"] or "text"
            made = created(e["created_at"], now)
            db.execute(
                "INSERT INTO entries (id, name, calories, protein, fiber, eaten_at, diary_date, source, is_estimate, "
                "raw_input, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    e["id"],
                    e["food_name"],
                    *(e[m] for m in MACROS),
                    with_offset(e["meal_time"], zone),
                    e.get("diary_date"),
                    source,
                    calc.guess_estimate(source),
                    e["raw_input"],
                    made,
                    made,
                ),
            )
        kept: dict[tuple[str, str], dict[str, Any]] = {}
        for w in sorted(weights, key=lambda w: w["id"]):
            key = (w["source"] or "user", with_offset(w["logged_at"], zone))
            if key in kept:
                dropped.append(kept[key])  # the old chart drew the last one entered
            kept[key] = w
        for (source, measured_at), w in kept.items():
            db.execute(
                "INSERT INTO weights VALUES (?, ?, 'lb', ?, ?, ?, ?)",
                (w["id"], w["weight_lbs"], measured_at, source, now, now),
            )
        db.execute("INSERT INTO target_defaults VALUES (?, ?, ?, ?)", (first_day, *(target[m] for m in MACROS)))
        for t in overrides:
            db.execute("INSERT INTO target_overrides VALUES (?, ?, ?, ?)", (t["date"], *(t[m] for m in MACROS)))
        for s in statuses:
            db.execute("INSERT INTO day_status VALUES (?, ?, ?)", (s["date"], s["status"] == "tracked", s.get("note")))
        db.execute("INSERT INTO settings VALUES ('timezone', ?)", (zone.key,))

        problems = compare(db, entries, weights, overrides, statuses, target)
        if problems:
            raise SystemExit("The import does not match the old diary, so nothing was saved:\n" + "\n".join(problems))
    return {
        "entries": len(entries),
        "days": len({old_day(e) for e in entries}),
        "weigh_ins": len(kept),
        "replaced_weigh_ins": [{"id": w["id"], "date": w["logged_at"][:10]} for w in dropped],
        "target_overrides": len(overrides),
        "untracked_days": sum(s["status"] != "tracked" for s in statuses),
    }


def compare(
    db: sqlite3.Connection,
    entries: list[dict[str, Any]],
    weights: list[dict[str, Any]],
    overrides: list[dict[str, Any]],
    statuses: list[dict[str, Any]],
    target: dict[str, float],
) -> list[str]:
    """Work out each day the old way from the old rows, and the new way from the new ones."""
    from .services import Diary

    service = Diary(Path())
    override = {t["date"]: {m: calc.number(t[m]) for m in MACROS} for t in overrides}
    default = {m: calc.number(target[m]) for m in MACROS}
    untracked = {s["date"] for s in statuses if s["status"] != "tracked"}
    days = sorted({old_day(e) for e in entries} | set(override) | untracked)
    problems = []
    for day in days:
        mine = [e for e in entries if old_day(e) == day]
        expected = {
            "count": len(mine),
            **{m: calc.number(sum(e[m] for e in mine)) for m in MACROS},
            "targets": override.get(day, default),
            "tracking_status": "not_tracked" if day in untracked else "tracked",
        }
        actual = service._days(db, date.fromisoformat(day), 1)[0]
        problems += [f"{day}: {k} differs" for k, v in expected.items() if actual[k] != v]

    old_weight: dict[str, tuple[str, float]] = {}
    for w in sorted(weights, key=lambda w: w["logged_at"]):
        day = w["logged_at"][:10]
        if day not in old_weight or w["logged_at"] >= old_weight[day][0]:
            old_weight[day] = (w["logged_at"], w["weight_lbs"])
    new_weight = {d.isoformat(): v for d, v in calc.latest_per_day(service._weights(db, "lb"))}
    if {d: v for d, (_, v) in old_weight.items()} != new_weight:
        problems.append("weight: the reading used for some days differs")
    return problems
