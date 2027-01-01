"""Every number the diary shows beyond a plain sum. Pure functions, so the page and agents always agree."""

import math
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

TOLERANCE = 1.05  # within 5% of the target still counts as on target
TREND_DAYS = 30
LB_PER_KG = 2.2046226218

Row = dict[str, Any]
Point = tuple[date, float]


def whole(value: float) -> str:
    return f"{math.floor(value + 0.5):,}"


def number(value: float) -> float | int:
    """Drop a pointless .0, and floating-point dust from sums."""
    value = round(value, 4)
    return int(value) if value == int(value) else value


def convert(value: float, unit: str, to: str) -> float:
    if unit == to:
        return value
    return value / LB_PER_KG if to == "kg" else value * LB_PER_KG


def guess_estimate(source: str) -> bool:
    """Whether numbers from this kind of source are an estimate, when the caller does not say."""
    source = source.lower()
    known = ("label", "packaged", "lookup", "verified", "prior", "user", "manual")
    return "estimate" in source or not any(word in source for word in known)


# --- calories and protein -------------------------------------------------------------------------


def is_logged(day: Row) -> bool:
    return day["count"] > 0 and day["tracking_status"] != "not_tracked"


def is_over(day: Row) -> bool:
    return day["calories"] > day["targets"]["calories"] * TOLERANCE


def nutrition(days: Sequence[Row], today: str) -> Row:
    """Stats over the finished days in the window. Unlogged and untracked days never count."""
    finished = [d for d in days if d["date"] < today]
    logged = [d for d in finished if is_logged(d)]

    def average(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 4) if values else None

    over = average([d["calories"] - d["targets"]["calories"] for d in logged])
    if over is None:
        headline = "Nothing logged"
    else:
        headline = f"{whole(abs(over))} cal {'over' if over > 0 else 'under'}, on average"
    return {
        "headline": headline,
        "finished_days": len(finished),
        "logged_days": len(logged),
        "on_target_days": sum(not is_over(d) for d in logged),
        "protein_met_days": sum(d["protein"] >= d["targets"]["protein"] for d in logged),
        "average_calories": average([d["calories"] for d in logged]),
        "average_protein": average([d["protein"] for d in logged]),
        "average_over_target": over,
    }


def advice(total: Row, target: Row) -> Row | None:
    """Turn what is left of calories and protein into one instruction. Protein has 4 cal per gram."""
    calories = target["calories"] - total["calories"]
    protein = target["protein"] - total["protein"]
    if protein <= 0:
        if calories >= 0:
            return None
        return {
            "tone": "over",
            "title": "Protein is done, calories are over",
            "body": "Anything else today adds to the overage.",
        }
    cost = protein * 4
    grams, left, needs = whole(protein), whole(calories), whole(cost)
    if calories <= 0:
        body = f"{grams} g protein short. Closing the gap adds at least {needs} cal."
        return {"tone": "over", "title": "Calories are used up", "body": body}
    if cost > calories:
        body = f"{grams} g needs at least {needs} cal and {left} are left."
        return {"tone": "over", "title": "Protein no longer fits", "body": body}
    if cost > calories * 0.45:
        body = f"{grams} g protein in {left} cal. The protein alone takes about {needs}."
        return {"tone": "lean", "title": "Go lean from here", "body": body}
    return {"tone": "ok", "title": "Plenty of room", "body": f"{grams} g protein to fit in {left} cal."}


# --- weight ---------------------------------------------------------------------------------------


def latest_per_day(readings: Sequence[Row]) -> list[Point]:
    """One weigh-in per day: the latest, or the last one entered when the times are equal."""
    best: dict[str, Row] = {}
    for reading in sorted(readings, key=lambda r: (r["measured_at"], r["id"])):
        best[reading["measured_at"][:10]] = reading
    return [(date.fromisoformat(day), best[day]["weight"]) for day in sorted(best)]


def fit(points: Sequence[Point], at: date) -> tuple[float, float, float]:
    """Least-squares line through the points: (slope per day, value on `at`, plain mean)."""
    xs = [(day - at).days for day, _ in points]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(value for _, value in points) / len(points)
    spread = sum((x - mean_x) ** 2 for x in xs)
    slope = sum((x - mean_x) * (v - mean_y) for x, (_, v) in zip(xs, points, strict=True)) / spread if spread else 0.0
    return slope, mean_y - slope * mean_x, mean_y


def window(points: Sequence[Point], end: date) -> list[Point]:
    return [p for p in points if end - timedelta(days=TREND_DAYS - 1) <= p[0] <= end]


def long_enough(points: Sequence[Point], end: date) -> bool:
    return len(points) >= 3 and (end - points[0][0]).days >= 14


def smooth(points: Sequence[Point]) -> list[Point]:
    """Each day's value on the 30-day fit ending that day, so the line ends exactly on the trend."""
    line = []
    for day, _ in points:
        recent = window(points, day)
        _, value, mean = fit(recent, day)
        line.append((day, value if long_enough(recent, day) else mean))
    return line


def planned(goal: Row, day: date) -> float:
    start, end = date.fromisoformat(goal["start_date"]), date.fromisoformat(goal["target_date"])
    fraction = min(1.0, max(0.0, (day - start).days / (end - start).days))
    return goal["start_weight"] + (goal["target_weight"] - goal["start_weight"]) * fraction


def short_date(day: date) -> str:
    return f"{day:%b} {day.day}"


def weight_trend(readings: Sequence[Row], goal: Row | None, today: date, unit: str) -> Row:
    """Everything the weight card shows. Weights and goal are already in `unit`."""
    points = [p for p in latest_per_day(readings) if p[0] <= today]
    if goal:
        points = [p for p in points if p[0] >= date.fromisoformat(goal["start_date"])]
    deadline = date.fromisoformat(goal["target_date"]) if goal else None
    latest = points[-1] if points else None
    recent = window(points, today)

    trend: Row | None = None
    fresh = latest is not None and (today - latest[0]).days <= 7
    if fresh and recent and long_enough(recent, recent[-1][0]) and not (deadline and today >= deadline):
        slope, current, _ = fit(recent, today)
        trend = {"current": current, "weekly_rate": slope * 7, "days": len(recent), "projected": None}
        if deadline:
            trend["projected"] = current + slope * (deadline - today).days

    return {
        "unit": unit,
        "goal": goal,
        "latest": {"date": latest[0].isoformat(), "weight": latest[1]} if latest else None,
        "readings": [
            {"date": d.isoformat(), "weight": v, "planned": planned(goal, d) if goal else None} for d, v in points
        ],
        "smoothed": [{"date": d.isoformat(), "weight": v} for d, v in smooth(points)],
        "planned_today": planned(goal, today) if goal else None,
        "trend": trend,
        **pace(trend, goal, latest, today, unit),
    }


def pace(trend: Row | None, goal: Row | None, latest: Point | None, today: date, unit: str) -> Row:
    """The headline: how fast weight is changing, against the pace the goal still needs."""
    deadline = date.fromisoformat(goal["target_date"]) if goal else None
    if trend is None:
        if goal and deadline and today >= deadline:
            detail = f"The goal date, {short_date(deadline)}, has passed"
        else:
            detail = "Weigh in at least 3 times over 2 weeks to see your pace"
        headline = f"{latest[1]:.1f} {unit}" if latest else "No weigh-ins yet"
        return {"headline": headline, "detail": detail, "tone": None, "needed_weekly_rate": None}

    rate = trend["weekly_rate"]
    steady = abs(rate) < 0.05
    headline = "Holding steady" if steady else f"{'Losing' if rate < 0 else 'Gaining'} {abs(rate):.1f} {unit}/week"
    if not goal or not deadline:
        return {"headline": headline, "detail": None, "tone": None, "needed_weekly_rate": None}

    # Measured in the direction of the goal, so that gaining toward a higher weight is progress too.
    sign = 1 if goal["target_weight"] > goal["start_weight"] else -1
    need = (goal["target_weight"] - trend["current"]) * sign / ((deadline - today).days / 7)
    progress = rate * sign
    target, when = f"{goal['target_weight']:.1f}", short_date(deadline)
    if need <= 0:
        tone, detail = "good", f"You are at your {target} {unit} goal"
    elif progress >= need * 0.9:
        tone, detail = "good", f"Fast enough to reach {target} by {when}"
    else:
        tone = "slow" if progress >= 0.05 else "off"
        detail = f"Need to {'gain' if sign > 0 else 'lose'} {need:.1f} {unit}/week to reach {target} by {when}"
    return {"headline": headline, "detail": detail, "tone": tone, "needed_weekly_rate": need * sign}
