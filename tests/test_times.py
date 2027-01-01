from datetime import UTC, date, datetime

import pytest
from food_diary import times
from food_diary.errors import ApiError

CHICAGO = times.zone("America/Chicago")
NOW = datetime(2026, 3, 20, 18, 0, 30, 999, tzinfo=UTC)


def read(text, now=NOW, tz=CHICAGO):
    return times.stamp(times.parse_time(text, now, tz))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (None, "2026-03-20T13:00:30-05:00"),
        ("  ", "2026-03-20T13:00:30-05:00"),
        ("9:05", "2026-03-20T09:05:00-05:00"),
        ("yesterday 21:30", "2026-03-19T21:30:00-05:00"),
        ("2026-03-01 08:00", "2026-03-01T08:00:00-06:00"),  # before the clocks changed
        ("2026-03-20T12:00:00+05:30", "2026-03-20T12:00:00+05:30"),  # an offset is kept as given
        ("2026-03-20T13:04", "2026-03-20T13:04:00-05:00"),  # a little ahead is fine
        ("2026-03-19T10:00:00Z", "2026-03-19T10:00:00+00:00"),
    ],
)
def test_reads_times(text, expected):
    assert read(text) == expected


@pytest.mark.parametrize("text", ["13:30", "25:00", "noon", "2026-03-20", "2026-13-01T10:00", "2026-03-21T01:00"])
def test_refuses_future_and_unreadable_times(text):
    with pytest.raises(ApiError):
        read(text)


def test_clock_changes():
    with pytest.raises(ApiError, match="did not exist"):
        read("2026-03-08 02:30")
    later = datetime(2026, 11, 2, tzinfo=UTC)
    assert read("2026-11-01 01:30", later) == "2026-11-01T01:30:00-05:00"  # the first of the two


@pytest.mark.parametrize("name", ["", "Mars/Base", "../etc/passwd", "/etc/passwd"])
def test_refuses_bad_zones(name):
    with pytest.raises(ApiError):
        times.zone(name)


def test_diary_date():
    def move(text):
        return times.diary_date(text, "2026-03-20T01:00:00-05:00", date(2026, 3, 20))

    assert move("previous") == "2026-03-19"
    assert move("2026-03-21") == move("next") == "2026-03-21"
    assert move("auto") is move(None) is move("2026-03-20") is None
    with pytest.raises(ApiError, match="more than a day"):
        move("2026-03-17")
