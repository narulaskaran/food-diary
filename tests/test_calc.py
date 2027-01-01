"""The cases the older JavaScript was tested with, with made-up numbers, plus goals that go up."""

from datetime import date, timedelta

import pytest
from food_diary import calc

TARGET = {"calories": 2000, "protein": 100, "fiber": 30}
GOAL = {"start_date": "2026-01-01", "start_weight": 180, "target_date": "2026-07-01", "target_weight": 170}


def day(when, calories, protein=0, status="tracked"):
    count = 1 if calories else 0
    return {
        "date": when,
        "calories": calories,
        "protein": protein,
        "count": count,
        "targets": TARGET,
        "tracking_status": status,
    }


def readings(*pairs):
    return [{"id": i, "measured_at": when, "weight": weight} for i, (when, weight) in enumerate(pairs)]


def trend(pairs, goal=GOAL, today="2026-03-20"):
    return calc.weight_trend(readings(*pairs), goal, date.fromisoformat(today), "lb")


def test_stats_skip_today_unlogged_and_untracked_days():
    days = [
        day("2026-03-16", 0),
        day("2026-03-17", 2700, 60),
        day("2026-03-18", 2100, 100),  # 5% over is still on target
        day("2026-03-19", 500, 10, "not_tracked"),
        day("2026-03-20", 900, 30),
    ]
    stats = calc.nutrition(days, "2026-03-20")
    assert (stats["finished_days"], stats["logged_days"]) == (4, 2)
    assert (stats["on_target_days"], stats["protein_met_days"]) == (1, 1)
    assert (stats["average_calories"], stats["average_protein"], stats["average_over_target"]) == (2400, 80, 400)
    assert stats["headline"] == "400 cal over, on average"


def test_no_logged_days_gives_no_average_rather_than_zero():
    stats = calc.nutrition([day("2026-03-16", 0)], "2026-03-20")
    assert stats["average_calories"] is None and stats["headline"] == "Nothing logged"


@pytest.mark.parametrize(
    ("calories", "protein", "title"),
    [
        (0, 0, "Plenty of room"),
        (1300, 10, "Go lean from here"),
        (1900, 30, "Protein no longer fits"),
        (2100, 30, "Calories are used up"),
        (2100, 100, "Protein is done, calories are over"),
        (1800, 100, None),
    ],
)
def test_advice(calories, protein, title):
    found = calc.advice({"calories": calories, "protein": protein}, TARGET)
    assert (found and found["title"]) == title


def test_advice_groups_thousands():
    assert "in 1,800 cal" in calc.advice({"calories": 200, "protein": 0}, {**TARGET, "protein": 210})["body"]


def test_plan_meets_both_ends_and_stops_there():
    assert calc.planned(GOAL, date(2026, 1, 1)) == calc.planned(GOAL, date(2025, 1, 1)) == 180
    assert calc.planned(GOAL, date(2026, 7, 1)) == calc.planned(GOAL, date(2028, 1, 1)) == 170


def test_latest_reading_of_a_day_wins_and_future_ones_are_ignored():
    found = trend(
        [
            ("2026-03-19T18:00", 176),
            ("2026-03-19T08:00", 177),
            ("2026-03-18", 178),
            ("2026-03-18", 179),
            ("2026-04-01", 1),
        ]
    )
    assert [r["weight"] for r in found["readings"]] == [179, 176]


def test_pace_is_a_30_day_fit_projected_to_the_goal_date():
    found = trend(
        [("2026-01-05", 300), ("2026-02-26", 181), ("2026-03-05", 180), ("2026-03-12", 179), ("2026-03-19", 178)]
    )
    assert found["trend"]["days"] == 4
    assert found["trend"]["weekly_rate"] == pytest.approx(-1)
    weeks = (date(2026, 7, 1) - date(2026, 3, 19)).days / 7
    assert found["trend"]["projected"] == pytest.approx(178 - weeks)
    assert found["smoothed"][-1]["weight"] == pytest.approx(178)
    assert (found["headline"], found["tone"]) == ("Losing 1.0 lb/week", "good")


@pytest.mark.parametrize(
    "pairs",
    [
        [],
        [("2026-03-19", 180)],
        [("2026-03-01", 180), ("2026-03-02", 180), ("2026-03-03", 180)],  # stale
        [("2026-03-17", 180), ("2026-03-18", 180), ("2026-03-19", 180)],  # too short a span
    ],
)
def test_no_pace_from_too_little_data(pairs):
    found = trend(pairs)
    assert found["trend"] is None and found["needed_weekly_rate"] is None
    assert "Weigh in" in found["detail"]


def steady(rate, start=180.0, goal=GOAL):
    first = date(2026, 2, 20)
    return trend([((first + timedelta(days=d)).isoformat(), start + rate * d / 7) for d in range(0, 29, 7)], goal)


@pytest.mark.parametrize(("rate", "tone"), [(0.3, "off"), (0, "off"), (-0.2, "slow"), (-1.5, "good")])
def test_tone_when_losing(rate, tone):
    assert steady(rate)["tone"] == tone


def test_at_goal_and_past_the_goal_date():
    assert steady(0, 169)["detail"] == "You are at your 170.0 lb goal"
    past = trend([("2026-07-02", 172)], today="2026-07-02")
    assert past["trend"] is None and past["headline"] == "172.0 lb" and "has passed" in past["detail"]


def test_gaining_toward_a_higher_goal_is_progress():
    goal = {**GOAL, "start_weight": 150, "target_weight": 160}
    gaining, losing = steady(1, 150, goal), steady(-1, 150, goal)
    assert gaining["tone"] == "good"
    assert losing["tone"] == "off" and losing["detail"].startswith("Need to gain")
    assert losing["needed_weekly_rate"] > 0


def test_without_a_goal_there_is_a_pace_but_no_plan():
    found = steady(-1, goal=None)
    assert found["headline"] == "Losing 1.0 lb/week" and found["detail"] is None
    assert found["planned_today"] is None and found["trend"]["projected"] is None


@pytest.mark.parametrize("source", ["estimate", "photo", "text", "restaurant_estimate"])
def test_estimates(source):
    assert calc.guess_estimate(source)


@pytest.mark.parametrize("source", ["label", "restaurant_lookup", "verified_prior_match", "user"])
def test_known_numbers(source):
    assert not calc.guess_estimate(source)
