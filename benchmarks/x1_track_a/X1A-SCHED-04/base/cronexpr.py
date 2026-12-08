"""Five-field cron expressions: ``minute hour day-of-month month day-of-week``.

Each field accepts ``*``, a number or name, ranges ``a-b``, steps ``*/n``, ``a-b/n`` and
``a/n`` (from ``a`` to the field maximum), and comma-separated lists of these. Month names
``JAN``-``DEC`` and day names ``SUN``-``SAT`` are case-insensitive. Day-of-week uses cron
numbering 0-6 with Sunday as 0. Macros such as ``@daily`` expand to five fields.

A time matches when its minute, hour and month are in their fields and its date passes
``CronExpr.day_matches``: the day of the month is in the day field and the weekday is in
the weekday field.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sched_errors import CronSyntaxError, SchedError
from timeutil import add_minutes, cron_weekday, floor_minute

MONTH_NAMES = {name: index for index, name in enumerate(
    ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), start=1)}
DAY_NAMES = {name: index for index, name in enumerate(("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"))}

MACROS = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
}

SEARCH_DAYS = 5 * 366


def _value(text: str, low: int, high: int, names) -> int:
    upper = text.strip().upper()
    if names and upper in names:
        value = names[upper]
    elif upper.isdigit():
        value = int(upper)
    else:
        raise CronSyntaxError(f"bad value {text!r}")
    if not low <= value <= high:
        raise CronSyntaxError(f"value {value} outside {low}-{high}")
    return value


def parse_field(text: str, low: int, high: int, names=None) -> frozenset:
    """The set of values one field selects."""
    values: set[int] = set()
    for part in text.split(","):
        if not part:
            raise CronSyntaxError(f"empty item in {text!r}")
        base, slash, step_text = part.partition("/")
        step = 1
        if slash:
            if not step_text.isdigit() or int(step_text) == 0:
                raise CronSyntaxError(f"bad step in {part!r}")
            step = int(step_text)
        if base == "*":
            start, stop = low, high
        elif "-" in base:
            first, last = base.split("-", 1)
            start, stop = _value(first, low, high, names), _value(last, low, high, names)
            if start > stop:
                raise CronSyntaxError(f"reversed range {base!r}")
        else:
            start = _value(base, low, high, names)
            stop = high if slash else start
        values.update(range(start, stop + 1, step))
    return frozenset(values)


def _compress(values) -> str:
    """``[1, 2, 3, 5]`` -> ``"1-3,5"``."""
    ordered = sorted(values)
    parts = []
    index = 0
    while index < len(ordered):
        end = index
        while end + 1 < len(ordered) and ordered[end + 1] == ordered[end] + 1:
            end += 1
        if end - index >= 2:
            parts.append(f"{ordered[index]}-{ordered[end]}")
        else:
            parts.extend(str(v) for v in ordered[index:end + 1])
        index = end + 1
    return ",".join(parts)


@dataclass(frozen=True)
class CronExpr:
    text: str
    minutes: frozenset
    hours: frozenset
    days: frozenset
    months: frozenset
    weekdays: frozenset
    day_star: bool = False
    weekday_star: bool = False

    def day_matches(self, day: date) -> bool:
        """Whether the date part of a time can match (the month is checked separately)."""
        return day.day in self.days and cron_weekday(day) in self.weekdays

    def matches(self, moment: datetime) -> bool:
        return (moment.minute in self.minutes and moment.hour in self.hours
                and moment.month in self.months and self.day_matches(moment.date()))

    def next_after(self, moment: datetime) -> datetime:
        """The first matching time strictly after ``moment``."""
        start = add_minutes(floor_minute(moment), 1)
        day = start.date()
        for _ in range(SEARCH_DAYS):
            if day.month in self.months and self.day_matches(day):
                for hour in sorted(self.hours):
                    for minute in sorted(self.minutes):
                        candidate = datetime(day.year, day.month, day.day, hour, minute)
                        if candidate >= start:
                            return candidate
            day += timedelta(days=1)
        raise SchedError(f"{self.text!r} does not match within {SEARCH_DAYS} days")

    def describe(self) -> str:
        """A compact description, one ``name=values`` item per field (``*`` for all values)."""
        fields = (("minute", self.minutes, 60), ("hour", self.hours, 24), ("day", self.days, 31),
                  ("month", self.months, 12), ("weekday", self.weekdays, 7))
        return " ".join(f"{name}={'*' if len(values) == size else _compress(values)}"
                        for name, values, size in fields)


def parse(text: str) -> CronExpr:
    """Parse a cron expression or macro; raise ``CronSyntaxError``."""
    if not isinstance(text, str):
        raise CronSyntaxError("a cron expression must be text")
    source = text.strip()
    expanded = MACROS.get(source.lower(), source)
    parts = expanded.split()
    if len(parts) != 5:
        raise CronSyntaxError(f"expected 5 fields, got {len(parts)}: {text!r}")
    return CronExpr(
        text=source,
        minutes=parse_field(parts[0], 0, 59),
        hours=parse_field(parts[1], 0, 23),
        days=parse_field(parts[2], 1, 31),
        months=parse_field(parts[3], 1, 12, MONTH_NAMES),
        weekdays=parse_field(parts[4], 0, 6, DAY_NAMES),
        day_star=parts[2].startswith("*"),
        weekday_star=parts[4].startswith("*"),
    )


def is_valid(text: str) -> bool:
    try:
        parse(text)
    except CronSyntaxError:
        return False
    return True
