"""Every read and write of the diary. The API, and later MCP, are thin layers over this class."""

import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import calc, times
from .db import connect, transaction
from .errors import ApiError, invalid, not_found

Row = dict[str, Any]
MACROS = ("calories", "protein", "fiber")
CHART_DAYS = 14
RECENT_WEIGHT_DAYS = 180  # shown when there is no goal to start from


def utc_now() -> datetime:
    return datetime.now(UTC)


class Diary:
    def __init__(self, path: Path, clock: Callable[[], datetime] = utc_now) -> None:
        self.path = path
        self.clock = clock

    # --- settings ---------------------------------------------------------------------------------

    def settings(self) -> Row:
        with connect(self.path) as db:
            return self._settings(db)

    def update_settings(self, changes: Row, timezone: str | None = None) -> Row:
        """Change the given settings. A new default target starts today, so past days keep theirs."""
        with transaction(self.path) as db:
            if "timezone" in changes:
                self._save(db, "timezone", times.zone(changes["timezone"] or "").key)
            if changes.get("weight_unit"):
                self._save(db, "weight_unit", changes["weight_unit"])
            current = self._settings(db)
            if not current["timezone"]:
                raise invalid("Set a default timezone first, such as America/Chicago.", "timezone_required")
            today = self._now(db, timezone).date()
            if changes.get("target"):
                target = {**(current["target"] or {}), **changes["target"]}
                missing = [m for m in MACROS if m not in target]
                if missing:
                    raise invalid(f"The first default target also needs: {', '.join(missing)}.")
                db.execute(
                    "INSERT OR REPLACE INTO target_defaults VALUES (?, ?, ?, ?)",
                    (today.isoformat(), *(target[m] for m in MACROS)),
                )
            if "goal" in changes:
                if changes["goal"] is None:
                    db.execute("DELETE FROM settings WHERE key = 'goal'")
                else:
                    goal = self._new_goal(db, changes["goal"], current["weight_unit"], today)
                    self._save(db, "goal", json.dumps(goal))
            return self._settings(db)

    def _settings(self, db: sqlite3.Connection) -> Row:
        saved = {r["key"]: r["value"] for r in db.execute("SELECT key, value FROM settings")}
        target = db.execute("SELECT * FROM target_defaults ORDER BY effective_from DESC LIMIT 1").fetchone()
        unit = saved.get("weight_unit", "lb")
        return {
            "setup_complete": bool(saved.get("timezone") and target),
            "timezone": saved.get("timezone"),
            "weight_unit": unit,
            "target": self._macros(target) if target else None,
            "goal": self._goal_in(json.loads(saved["goal"]), unit) if "goal" in saved else None,
        }

    @staticmethod
    def _save(db: sqlite3.Connection, key: str, value: str) -> None:
        db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))

    @staticmethod
    def _goal_in(goal: Row, unit: str) -> Row:
        def shown(value: float) -> float:
            return value if goal["unit"] == unit else round(calc.convert(value, goal["unit"], unit), 1)

        return {
            **goal,
            "unit": unit,
            "start_weight": shown(goal["start_weight"]),
            "target_weight": shown(goal["target_weight"]),
        }

    def _new_goal(self, db: sqlite3.Connection, goal: Row, unit: str, today: date) -> Row:
        unit = goal.get("unit") or unit
        start = times.parse_day(goal.get("start_date") or "today", today)
        end = times.parse_day(goal["target_date"], today)
        weight = goal.get("start_weight")
        if weight is None:
            readings = calc.latest_per_day(self._weights(db, unit))
            if not readings:
                raise invalid("Log a weight first, or give the goal a start_weight.", "start_weight_required")
            weight = round(readings[-1][1], 1)
        if end <= start:
            raise invalid("The goal's target_date must be after its start_date.")
        if weight == goal["target_weight"]:
            raise invalid("The goal's target_weight is the same as its start_weight.")
        return {
            "start_date": start.isoformat(),
            "start_weight": weight,
            "target_date": end.isoformat(),
            "target_weight": goal["target_weight"],
            "unit": unit,
        }

    def _now(self, db: sqlite3.Connection, timezone: str | None) -> datetime:
        """The current time in the caller's zone, or in the default one."""
        return self.clock().astimezone(self._zone(db, timezone))

    @staticmethod
    def _zone(db: sqlite3.Connection, timezone: str | None) -> ZoneInfo:
        if timezone:
            return times.zone(timezone)
        saved = db.execute("SELECT value FROM settings WHERE key = 'timezone'").fetchone()
        return times.zone(saved["value"] if saved else "UTC")

    def require_setup(self) -> None:
        if not self.settings()["setup_complete"]:
            raise ApiError(
                409,
                "setup_required",
                "Finish setup first: PATCH /api/settings (in MCP, update_settings) with a timezone and a default "
                "target (calories, protein and fiber). Ask the owner for these; do not guess them.",
            )

    # --- entries ----------------------------------------------------------------------------------

    def log(self, new: Row, timezone: str | None = None) -> Row:
        now = times.utc_stamp(self.clock())
        with transaction(self.path) as db:
            if new.get("request_id"):
                done = db.execute("SELECT * FROM entries WHERE request_id = ?", (new["request_id"],)).fetchone()
                if done:
                    return self._entry_result(db, done, timezone)
            zone = self._zone(db, timezone)
            when = times.parse_time(new.get("eaten_at"), self.clock(), zone)
            eaten_at = times.stamp(when)
            today = self._now(db, timezone).date()
            moved = times.diary_date(new.get("diary_date"), eaten_at, today)
            if not new.get("allow_duplicate"):
                self._check_duplicate(db, new["name"], moved or eaten_at[:10])
            source = new.get("source") or "estimate"
            guess = new.get("is_estimate")
            values = {
                "name": new["name"],
                **{m: new[m] for m in MACROS},
                "eaten_at": eaten_at,
                "diary_date": moved,
                "source": source,
                "is_estimate": calc.guess_estimate(source) if guess is None else guess,
                "raw_input": new.get("raw_input"),
                "request_id": new.get("request_id"),
                "created_at": now,
                "updated_at": now,
            }
            return self._entry_result(db, self._entry(db, self._insert(db, "entries", values)), timezone)

    def edit(self, entry_id: int, changes: Row, timezone: str | None = None) -> Row:
        with transaction(self.path) as db:
            entry = self._entry(db, entry_id, live=True)
            changes = dict(changes)
            today = self._now(db, timezone).date()
            eaten_at = entry["eaten_at"]
            if changes.get("eaten_at"):
                when = times.parse_time(changes["eaten_at"], self.clock(), self._zone(db, timezone))
                changes["eaten_at"] = eaten_at = times.stamp(when)
            if "diary_date" in changes:
                changes["diary_date"] = times.diary_date(changes["diary_date"], eaten_at, today)
            elif entry["diary_date"] and eaten_at[:10] != entry["eaten_at"][:10]:
                changes["diary_date"] = None  # it was set for the old date
            if changes.get("source") and "is_estimate" not in changes:
                changes["is_estimate"] = calc.guess_estimate(changes["source"])
            self._update(db, "entries", entry_id, changes)
            return self._entry_result(db, self._entry(db, entry_id), timezone)

    def delete(self, entry_id: int, timezone: str | None = None) -> Row:
        with transaction(self.path) as db:
            self._entry(db, entry_id, live=True)
            self._update(db, "entries", entry_id, {"deleted_at": times.utc_stamp(self.clock())})
            return self._entry_result(db, self._entry(db, entry_id), timezone)

    def restore(self, entry_id: int, timezone: str | None = None) -> Row:
        with transaction(self.path) as db:
            if self._entry(db, entry_id)["deleted_at"]:
                self._update(db, "entries", entry_id, {"deleted_at": None})
            return self._entry_result(db, self._entry(db, entry_id), timezone)

    def foods(self, query: str, limit: int) -> list[Row]:
        """How foods matching the query were logged before, most recent first."""
        pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        with connect(self.path) as db:
            rows = db.execute(
                "SELECT name, calories, protein, fiber, COUNT(*) AS times_logged, MAX(day) AS last_logged "
                "FROM live_entries WHERE name LIKE ? ESCAPE '\\' "
                "GROUP BY lower(name), calories, protein, fiber ORDER BY last_logged DESC, MAX(id) DESC LIMIT ?",
                (pattern, limit),
            )
            return [{**dict(r), **self._macros(r)} for r in rows]

    def _check_duplicate(self, db: sqlite3.Connection, name: str, day: str) -> None:
        twin = db.execute(
            "SELECT * FROM live_entries WHERE day = ? AND lower(name) = lower(?) ORDER BY id DESC LIMIT 1", (day, name)
        ).fetchone()
        if twin:
            raise ApiError(
                409,
                "possible_duplicate",
                f"'{twin['name']}' is already logged on {day} at {twin['eaten_at'][11:16]} (#{twin['id']}). "
                "If this is a second serving, send it again with allow_duplicate. To correct it, edit that entry.",
                {"existing": self._entry_json(twin)},
            )

    def _entry(self, db: sqlite3.Connection, entry_id: int, live: bool = False) -> sqlite3.Row:
        row = db.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None or (live and row["deleted_at"]):
            raise not_found(f"entry #{entry_id}")
        return row

    def _entry_result(self, db: sqlite3.Connection, row: sqlite3.Row, timezone: str | None) -> Row:
        return {"entry": self._entry_json(row), "day": self._day(db, row["day"], self._now(db, timezone).date())}

    def _entry_json(self, row: sqlite3.Row) -> Row:
        entry = {k: row[k] for k in row.keys() if k != "request_id"}  # noqa: SIM118 - sqlite3.Row iterates values
        return {**entry, **self._macros(row), "is_estimate": bool(row["is_estimate"])}

    # --- days and targets -------------------------------------------------------------------------

    def day(self, text: str, timezone: str | None = None) -> Row:
        with connect(self.path) as db:
            today = self._now(db, timezone).date()
            return self._day(db, times.parse_day(text, today).isoformat(), today)

    def days(self, end: str, count: int, timezone: str | None = None) -> list[Row]:
        with connect(self.path) as db:
            last = times.parse_day(end, self._now(db, timezone).date())
            return self._days(db, last, count)

    def set_status(self, text: str, tracked: bool, note: str | None, timezone: str | None = None) -> Row:
        with transaction(self.path) as db:
            today = self._now(db, timezone).date()
            day = times.parse_day(text, today).isoformat()
            if tracked and not note:
                db.execute("DELETE FROM day_status WHERE day = ?", (day,))
            else:
                db.execute("INSERT OR REPLACE INTO day_status VALUES (?, ?, ?)", (day, tracked, note))
            return self._day(db, day, today)

    def set_target(self, text: str, changes: Row, timezone: str | None = None) -> Row:
        """Override one day. Anything not given keeps that day's current value."""
        if not changes:
            raise invalid("Nothing to change.")
        with transaction(self.path) as db:
            today = self._now(db, timezone).date()
            day = times.parse_day(text, today).isoformat()
            target = {**self._target(db, day)[0], **changes}
            db.execute(
                "INSERT OR REPLACE INTO target_overrides VALUES (?, ?, ?, ?)", (day, *(target[m] for m in MACROS))
            )
            return self._day(db, day, today)

    def clear_target(self, text: str, timezone: str | None = None) -> Row:
        with transaction(self.path) as db:
            today = self._now(db, timezone).date()
            day = times.parse_day(text, today).isoformat()
            db.execute("DELETE FROM target_overrides WHERE day = ?", (day,))
            return self._day(db, day, today)

    def _day(self, db: sqlite3.Connection, day: str, today: date) -> Row:
        summary = self._days(db, date.fromisoformat(day), 1)[0]
        target = summary["targets"]
        status = db.execute("SELECT note FROM day_status WHERE day = ?", (day,)).fetchone()
        rows = db.execute("SELECT * FROM live_entries WHERE day = ?", (day,)).fetchall()
        # By the instant, so that a day spent across timezones still reads in order.
        rows.sort(key=lambda r: (datetime.fromisoformat(r["eaten_at"]), r["id"]))
        is_today = day == today.isoformat()
        return {
            **summary,
            "is_today": is_today,
            "note": status["note"] if status else None,
            "left": {m: calc.number(target[m] - summary[m]) for m in MACROS},
            "advice": calc.advice(summary, target) if is_today else None,
            "entries": [self._entry_json(r) for r in rows],
        }

    def _days(self, db: sqlite3.Connection, end: date, count: int) -> list[Row]:
        days = [(end - timedelta(days=back)).isoformat() for back in range(count - 1, -1, -1)]
        sums = {
            r["day"]: r
            for r in db.execute(
                "SELECT day, COUNT(*) AS count, SUM(calories) AS calories, SUM(protein) AS protein, "
                "SUM(fiber) AS fiber FROM live_entries WHERE day BETWEEN ? AND ? GROUP BY day",
                (days[0], days[-1]),
            )
        }
        untracked = {r["day"] for r in db.execute("SELECT day FROM day_status WHERE NOT tracked")}
        result = []
        for day in days:
            total, (target, origin) = sums.get(day), self._target(db, day)
            row = {
                "date": day,
                "count": total["count"] if total else 0,
                **(self._macros(total) if total else dict.fromkeys(MACROS, 0)),
                "targets": target,
                "target_source": origin,
                "tracking_status": "not_tracked" if day in untracked else "tracked",
            }
            logged = calc.is_logged(row)
            result.append({**row, "is_logged": logged, "is_over": logged and calc.is_over(row)})
        return result

    def _target(self, db: sqlite3.Connection, day: str) -> tuple[Row, str]:
        """The day's override, or the default in force then, or the first default for days before it."""
        row = db.execute("SELECT * FROM target_overrides WHERE day = ?", (day,)).fetchone()
        if row:
            return self._macros(row), "override"
        row = db.execute(
            "SELECT * FROM target_defaults ORDER BY effective_from <= ? DESC, "
            "CASE WHEN effective_from <= ? THEN effective_from END DESC, effective_from LIMIT 1",
            (day, day),
        ).fetchone()
        return self._macros(row), "default"

    @staticmethod
    def _macros(row: sqlite3.Row) -> Row:
        return {m: calc.number(row[m]) for m in MACROS}

    # --- weight and trends ------------------------------------------------------------------------

    def weights(self, since: str | None, limit: int, timezone: str | None = None) -> list[Row]:
        """Weigh-ins in the order they were measured; the newest ones when there are more than the limit."""
        with connect(self.path) as db:
            first = times.parse_day(since, self._now(db, timezone).date()).isoformat() if since else ""
            return [w for w in self._weights(db) if w["measured_at"] >= first][-limit:]

    def log_weight(self, new: Row, timezone: str | None = None) -> Row:
        """Save a weigh-in. Sending the same source and time again corrects it instead of adding another."""
        now = times.utc_stamp(self.clock())
        with transaction(self.path) as db:
            unit = new.get("unit") or self._settings(db)["weight_unit"]
            source = new.get("source") or "manual"
            measured_at = self._measured_at(db, new.get("measured_at"), timezone)
            db.execute(
                "INSERT INTO weights (value, unit, measured_at, source, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (source, measured_at) "
                "DO UPDATE SET value = excluded.value, unit = excluded.unit, updated_at = excluded.updated_at",
                (new["value"], unit, measured_at, source, now, now),
            )
            key = (source, measured_at)
            row = db.execute("SELECT id FROM weights WHERE source = ? AND measured_at = ?", key).fetchone()
            return self._weight(db, row["id"])

    def edit_weight(self, weight_id: int, changes: Row, timezone: str | None = None) -> Row:
        with transaction(self.path) as db:
            self._weight(db, weight_id)
            if changes.get("measured_at"):
                changes = {**changes, "measured_at": self._measured_at(db, changes["measured_at"], timezone)}
            try:
                self._update(db, "weights", weight_id, changes)
            except sqlite3.IntegrityError:
                raise ApiError(409, "conflict", "Another weigh-in has the same source and time.") from None
            return self._weight(db, weight_id)

    def delete_weight(self, weight_id: int) -> Row:
        with transaction(self.path) as db:
            gone = self._weight(db, weight_id)
            db.execute("DELETE FROM weights WHERE id = ?", (weight_id,))
            return gone

    def trends(self, timezone: str | None = None) -> Row:
        """Everything both trend cards draw, and the answer to "am I on track?"."""
        with connect(self.path) as db:
            today = self._now(db, timezone).date()
            settings = self._settings(db)
            days = self._days(db, today, CHART_DAYS)
            goal = settings["goal"]
            readings = self._weights(db, settings["weight_unit"])
            if not goal:
                first = (today - timedelta(days=RECENT_WEIGHT_DAYS)).isoformat()
                readings = [r for r in readings if r["measured_at"] >= first]
            return {
                "today": today.isoformat(),
                "nutrition": {**calc.nutrition(days, today.isoformat()), "days": days},
                "weight": calc.weight_trend(readings, goal, today, settings["weight_unit"]),
            }

    def _measured_at(self, db: sqlite3.Connection, text: str | None, timezone: str | None) -> str:
        zone = self._zone(db, timezone)
        if text and times.DAY.fullmatch(text):
            today = self._now(db, timezone).date()
            day = times.parse_day(text, today)
            if day > today:
                raise invalid(f"{day} is in the future.", "future_time")
            return day.isoformat()
        return times.stamp(times.parse_time(text, self.clock(), zone))

    def _weights(self, db: sqlite3.Connection, unit: str | None = None) -> list[Row]:
        unit = unit or self._settings(db)["weight_unit"]
        rows = db.execute("SELECT * FROM weights ORDER BY measured_at, id")
        return [
            {**dict(r), "weight": calc.convert(r["value"], r["unit"], unit), "weight_unit": unit}
            for r in rows.fetchall()
        ]

    def _weight(self, db: sqlite3.Connection, weight_id: int) -> Row:
        for weight in self._weights(db):
            if weight["id"] == weight_id:
                return weight
        raise not_found(f"weigh-in #{weight_id}")

    # --- whole diary ------------------------------------------------------------------------------

    def export(self) -> Row:
        """Everything, including deleted entries, as it is stored."""
        tables = ("entries", "weights", "target_defaults", "target_overrides", "day_status", "settings")
        with connect(self.path) as db:
            db.execute("BEGIN")
            return {
                "exported_at": times.utc_stamp(self.clock()),
                "version": db.execute("PRAGMA user_version").fetchone()[0],
                **{t: [dict(r) for r in db.execute(f"SELECT * FROM {t}")] for t in tables},  # noqa: S608
            }

    # --- shared SQL -------------------------------------------------------------------------------
    # Table and column names here come from this file or from validated request models, never from text.

    @staticmethod
    def _insert(db: sqlite3.Connection, table: str, values: Row) -> int:
        columns, marks = ", ".join(values), ", ".join("?" * len(values))
        cursor = db.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values()))  # noqa: S608
        return cursor.lastrowid or 0

    def _update(self, db: sqlite3.Connection, table: str, row_id: int, changes: Row) -> None:
        if not changes:
            raise invalid("Nothing to change.")
        changes = {**changes, "updated_at": times.utc_stamp(self.clock())}
        sets = ", ".join(f"{column} = ?" for column in changes)
        db.execute(f"UPDATE {table} SET {sets} WHERE id = ?", (*changes.values(), row_id))  # noqa: S608
