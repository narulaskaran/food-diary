"""Times and days. Pure functions; the caller passes the current time.

A stored time keeps the UTC offset it was logged with. Its day is the date written in it, and is never
recalculated through UTC, so travel and clock changes cannot move a meal to another day.
"""

import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from .errors import invalid

FUTURE_SLACK = timedelta(minutes=5)
CLOCK = re.compile(r"(yesterday\s+|today\s+)?(\d{1,2}):(\d{2})", re.I)
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def zone(name: str) -> ZoneInfo:
    try:
        if not name or name.startswith((".", "/")):
            raise ValueError(name)
        return ZoneInfo(name)
    except (ValueError, OSError, KeyError):
        raise invalid(f"Unknown timezone '{name}'. Use a name such as America/Chicago.", "invalid_timezone") from None


def stamp(when: datetime) -> str:
    return when.isoformat(timespec="seconds")


def utc_stamp(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_day(text: str, today: date) -> date:
    if text == "today":
        return today
    if text == "yesterday":
        return today - timedelta(days=1)
    try:
        if not DAY.fullmatch(text):
            raise ValueError
        return date.fromisoformat(text)
    except ValueError:
        raise invalid(f"Cannot read the day '{text}'. Use YYYY-MM-DD, 'today' or 'yesterday'.", "invalid_day") from None


def place(local: datetime, tz: ZoneInfo) -> datetime:
    """Put a clock time in a zone. If it happens twice, this is the first one."""
    when = local.replace(tzinfo=tz, fold=0)
    if when.astimezone(UTC).astimezone(tz).replace(tzinfo=None) != local:
        raise invalid(f"{local:%H:%M} did not exist on {local:%Y-%m-%d} in {tz.key}: the clocks moved forward.")
    return when


def parse_time(text: str | None, now: datetime, tz: ZoneInfo) -> datetime:
    """Read when something happened. Nothing means now.

    Accepts a full time with or without an offset, 'HH:MM' for today, and 'yesterday HH:MM'.
    """
    current = now.astimezone(tz).replace(microsecond=0)
    if text is None or not text.strip():
        return current
    text = text.strip()
    clock = CLOCK.fullmatch(text)
    try:
        if clock:
            back = 1 if (clock[1] or "").strip().lower() == "yesterday" else 0
            start = datetime.combine(current.date() - timedelta(days=back), datetime.min.time())
            when = place(start.replace(hour=int(clock[2]), minute=int(clock[3])), tz)
        else:
            if DAY.fullmatch(text):
                raise ValueError
            when = datetime.fromisoformat(text).replace(microsecond=0)
            if when.tzinfo is None:
                when = place(when, tz)
    except ValueError:
        raise invalid(
            f"Cannot read the time '{text}'. Use HH:MM, 'yesterday HH:MM' or YYYY-MM-DDTHH:MM.",
            "invalid_time",
        ) from None
    if when > current + FUTURE_SLACK:
        raise invalid(
            f"{when:%Y-%m-%d %H:%M} is in the future (it is {current:%Y-%m-%d %H:%M}). "
            "If it was the day before, use 'yesterday HH:MM' or a full date.",
            "future_time",
        )
    return when


def diary_date(text: str | None, eaten_at: str, today: date) -> str | None:
    """The day a meal counts toward, or None when that is simply the day it was eaten."""
    if text is None or text == "auto":
        return None
    own = date.fromisoformat(eaten_at[:10])
    if text == "previous":
        day = own - timedelta(days=1)
    elif text == "next":
        day = own + timedelta(days=1)
    else:
        day = parse_day(text, today)
    if abs((day - own).days) > 1:
        raise invalid(f"{day} is more than a day from when it was eaten ({own}). Correct the time instead.")
    return None if day == own else day.isoformat()
