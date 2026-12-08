"""Time helpers shared by the whole library.

All times are naive ``datetime`` values in UTC with minute precision. Text times use the
format ``YYYY-MM-DDTHH:MM``. Weekdays use cron numbering: Sunday is 0, Saturday is 6.
"""

import calendar
from datetime import date, datetime, timedelta

from sched_errors import SchedError

TIME_FORMAT = "%Y-%m-%dT%H:%M"
MINUTES_PER_DAY = 24 * 60


def parse_time(text: str) -> datetime:
    """Parse ``YYYY-MM-DDTHH:MM``; raise ``SchedError`` for anything else."""
    try:
        return datetime.strptime(text.strip(), TIME_FORMAT)
    except (AttributeError, ValueError):
        raise SchedError(f"not a time: {text!r}") from None


def format_time(moment: datetime) -> str:
    return moment.strftime(TIME_FORMAT)


def as_time(value) -> datetime:
    """Accept a ``datetime`` (seconds are dropped) or a text time."""
    if isinstance(value, datetime):
        return floor_minute(value)
    return parse_time(value)


def floor_minute(moment: datetime) -> datetime:
    return moment.replace(second=0, microsecond=0)


def add_minutes(moment: datetime, minutes: int) -> datetime:
    return moment + timedelta(minutes=minutes)


def minutes_between(start: datetime, end: datetime) -> int:
    """Whole minutes from ``start`` to ``end`` (negative when ``end`` is earlier)."""
    return int((end - start).total_seconds() // 60)


def cron_weekday(day) -> int:
    """Cron weekday of a date or datetime: Sunday 0 ... Saturday 6."""
    return (day.weekday() + 1) % 7


def minute_of_day(moment: datetime) -> int:
    return moment.hour * 60 + moment.minute


def at_minute_of_day(day: date, minute: int) -> datetime:
    """The moment ``minute`` minutes after midnight of ``day``; 1440 is the next midnight."""
    return datetime(day.year, day.month, day.day) + timedelta(minutes=minute)


def iter_days(first: date, last: date):
    """Every date from ``first`` to ``last`` inclusive."""
    day = first
    while day <= last:
        yield day
        day += timedelta(days=1)


def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def parse_clock(text: str) -> int:
    """``HH:MM`` as minutes after midnight; ``24:00`` is allowed and means 1440."""
    hours, sep, minutes = text.strip().partition(":")
    if not sep or not hours.isdigit() or not minutes.isdigit() or len(minutes) != 2:
        raise SchedError(f"not a clock time: {text!r}")
    value = int(hours) * 60 + int(minutes)
    if int(minutes) > 59 or value > MINUTES_PER_DAY:
        raise SchedError(f"not a clock time: {text!r}")
    return value


def format_clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"
