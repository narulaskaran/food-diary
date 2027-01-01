"""A made-up diary to look at. It lives in its own temporary folder and never touches a real one."""

import random
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from . import times
from .db import prepare
from .services import Diary

DAYS = 75
TARGET = {"calories": 2000, "protein": 120, "fiber": 30}

# name, calories, protein, fiber, source
MEALS = {
    (7, 40): [
        ("Oatmeal with blueberries, 1 bowl", 310, 11, 8, "label"),
        ("Greek yogurt with granola", 340, 24, 4, "label"),
        ("Two eggs on sourdough", 360, 20, 3, "estimate"),
    ],
    (10, 15): [("Flat white", 120, 7, 0, "estimate"), ("Banana", 105, 1, 3, "estimate")],
    (12, 45): [
        ("Chicken burrito bowl", 680, 44, 13, "restaurant_lookup"),
        ("Lentil soup and bread", 520, 26, 16, "estimate"),
        ("Turkey sandwich and apple", 560, 34, 9, "photo"),
    ],
    (16, 0): [("Protein bar", 200, 20, 6, "label"), ("Hummus and carrots", 180, 6, 6, "label")],
    (19, 10): [
        ("Salmon, rice and broccoli", 640, 43, 6, "photo"),
        ("Chickpea curry with rice", 700, 22, 14, "estimate"),
        ("Pasta with turkey ragu", 760, 42, 8, "estimate"),
        ("Burger, fries and a milkshake", 1380, 46, 7, "restaurant_lookup"),
    ],
    (21, 0): [("Dark chocolate, 2 squares", 120, 2, 2, "label")],
}


def fill(path: Path, timezone: str = "America/Chicago", now: datetime | None = None) -> Diary:
    now = now or datetime.now(UTC)
    zone = times.zone(timezone)
    today = now.astimezone(zone).date()
    first = today - timedelta(days=DAYS)
    prepare(path)
    # Set up on the first day, so that every later day has its target and the goal starts there.
    start = datetime.combine(first, time(6, 30), zone).astimezone(UTC)
    early = Diary(path, lambda: start)
    early.update_settings({"timezone": timezone, "target": TARGET})
    early.log_weight({"value": 180, "unit": "lb", "source": "scale"})
    end = (first + timedelta(days=170)).isoformat()
    early.update_settings({"goal": {"target_weight": 170, "target_date": end}})

    diary = Diary(path, lambda: now)
    chance = random.Random(7)  # noqa: S311 - the same demo every time
    for number in range(1, DAYS + 1):
        day = first + timedelta(days=number)
        if day != today and number % 17 == 0:
            continue  # nobody logs every day
        if number % 3 == 0 and datetime.combine(day, time(6, 30), zone) <= now:
            weight = 180 - number * 0.085 + chance.uniform(-0.7, 0.7)
            diary.log_weight({"value": round(weight, 1), "measured_at": f"{day} 06:30", "source": "scale"})
        _eat(diary, day, now, zone, chance)
    diary.set_status((today - timedelta(days=5)).isoformat(), False, "Travel day")
    return diary


def _eat(diary: Diary, day: date, now: datetime, zone: times.ZoneInfo, chance: random.Random) -> None:
    for (hour, minute), choices in MEALS.items():
        name, calories, protein, fiber, source = chance.choice(choices)
        when = datetime.combine(day, time(hour, minute), zone) + timedelta(minutes=chance.randrange(0, 40))
        if when > now or (hour in (10, 21) and chance.random() < 0.35):
            continue
        entry = {"name": name, "calories": calories, "protein": protein, "fiber": fiber, "source": source}
        diary.log({**entry, "eaten_at": times.stamp(when), "raw_input": "Made up for the demo."})
