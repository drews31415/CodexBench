"""Planning helpers: list the times a cron expression selects over a period.

``occurrences`` walks the period day by day and skips days that cannot match before
looking at hours and minutes, which keeps long periods cheap.
"""

from datetime import date, datetime

from cronexpr import CronExpr
from timeutil import cron_weekday, iter_days


def _day_possible(expr: CronExpr, day: date) -> bool:
    return day.month in expr.months and day.day in expr.days and cron_weekday(day) in expr.weekdays


def occurrences(expr: CronExpr, start: datetime, end: datetime, limit: int = 10000) -> list[datetime]:
    """Matching times ``t`` with ``start < t <= end``, in order, at most ``limit`` of them."""
    found: list[datetime] = []
    if end <= start:
        return found
    hours = sorted(expr.hours)
    minutes = sorted(expr.minutes)
    for day in iter_days(start.date(), end.date()):
        if not _day_possible(expr, day):
            continue
        for hour in hours:
            for minute in minutes:
                moment = datetime(day.year, day.month, day.day, hour, minute)
                if start < moment <= end:
                    found.append(moment)
                    if len(found) >= limit:
                        return found
    return found


def next_runs(expr: CronExpr, after: datetime, count: int) -> list[datetime]:
    """The next ``count`` matching times after ``after``."""
    runs: list[datetime] = []
    moment = after
    for _ in range(count):
        moment = expr.next_after(moment)
        runs.append(moment)
    return runs


def upcoming(jobs, after: datetime, count: int) -> list[tuple[datetime, str]]:
    """The next ``count`` runs over several jobs, as ``(time, job name)`` ordered by time then name."""
    merged: list[tuple[datetime, str]] = []
    for job in jobs:
        merged.extend((moment, job.name) for moment in next_runs(job.expr, after, count))
    return sorted(merged)[:count]


def runs_per_day(expr: CronExpr, first: date, last: date) -> dict[date, int]:
    """Number of matching times on each date from ``first`` to ``last`` (dates without runs included)."""
    counts = {day: 0 for day in iter_days(first, last)}
    start = datetime(first.year, first.month, first.day)
    end = datetime(last.year, last.month, last.day, 23, 59)
    if counts:
        for moment in occurrences(expr, start, end):
            counts[moment.date()] += 1
        if expr.matches(start):
            counts[first] += 1
    return counts


def common_times(first: CronExpr, second: CronExpr, start: datetime, end: datetime) -> list[datetime]:
    """Times in ``(start, end]`` selected by both expressions."""
    other = set(occurrences(second, start, end))
    return [moment for moment in occurrences(first, start, end) if moment in other]
