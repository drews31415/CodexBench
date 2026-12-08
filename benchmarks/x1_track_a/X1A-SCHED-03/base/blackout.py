"""Blackout windows: times of day when no job may run.

A window is ``[start, end)`` in minutes of the day, optionally limited to some weekdays, and
written ``HH:MM-HH:MM`` or ``Sat,Sun HH:MM-HH:MM`` (``24:00`` is the end of the day). A
window never crosses midnight; use two windows instead.
"""

from dataclasses import dataclass
from datetime import date, datetime

from cronexpr import DAY_NAMES, parse_field
from sched_errors import BlackoutError, CronSyntaxError, SchedError
from timeutil import MINUTES_PER_DAY, at_minute_of_day, cron_weekday, format_clock, minute_of_day, parse_clock


@dataclass(frozen=True)
class Window:
    start: int
    end: int
    weekdays: frozenset | None = None
    label: str = ""

    def __post_init__(self):
        if not 0 <= self.start < self.end <= MINUTES_PER_DAY:
            raise BlackoutError(f"bad window {self.start}-{self.end}")

    def applies_on(self, day: date) -> bool:
        return self.weekdays is None or cron_weekday(day) in self.weekdays

    def contains(self, moment: datetime) -> bool:
        return self.applies_on(moment.date()) and self.start <= minute_of_day(moment) < self.end

    def end_on(self, moment: datetime) -> datetime:
        """The first minute after this window on the day of ``moment``."""
        return at_minute_of_day(moment.date(), self.end)

    def text(self) -> str:
        days = ""
        if self.weekdays is not None:
            names = {index: name.title() for name, index in DAY_NAMES.items()}
            days = ",".join(names[d] for d in sorted(self.weekdays)) + " "
        return f"{days}{format_clock(self.start)}-{format_clock(self.end)}"


def parse_window(text: str, label: str = "") -> Window:
    """Parse ``HH:MM-HH:MM`` with an optional leading weekday list."""
    parts = text.split()
    if len(parts) not in (1, 2):
        raise BlackoutError(f"bad blackout window: {text!r}")
    weekdays = None
    if len(parts) == 2:
        try:
            weekdays = parse_field(parts[0], 0, 6, DAY_NAMES)
        except CronSyntaxError as exc:
            raise BlackoutError(f"bad weekdays in {text!r}: {exc}") from None
    first, sep, last = parts[-1].partition("-")
    if not sep:
        raise BlackoutError(f"bad blackout window: {text!r}")
    try:
        start, end = parse_clock(first), parse_clock(last)
    except SchedError as exc:
        raise BlackoutError(str(exc)) from None
    return Window(start, end, weekdays, label or parts[-1])


class BlackoutCalendar:
    def __init__(self, windows=()):
        self.windows: list[Window] = []
        for window in windows:
            self.add(window)

    def add(self, window, label: str = "") -> Window:
        """Add a ``Window`` or a window text."""
        if isinstance(window, str):
            window = parse_window(window, label)
        self.windows.append(window)
        return window

    def __len__(self) -> int:
        return len(self.windows)

    def window_at(self, moment: datetime) -> Window | None:
        """The first added window that contains ``moment``."""
        for window in self.windows:
            if window.contains(moment):
                return window
        return None

    def contains(self, moment: datetime) -> bool:
        return self.window_at(moment) is not None

    def next_open(self, moment: datetime) -> datetime:
        """The first minute at or after ``moment`` that is outside every window."""
        window = self.window_at(moment)
        if window is None:
            return moment
        return window.end_on(moment)

    def blocked_minutes(self, day: date) -> int:
        """Minutes of ``day`` covered by at least one window (overlaps counted once)."""
        spans = sorted((w.start, w.end) for w in self.windows if w.applies_on(day))
        total = 0
        current_start = current_end = None
        for start, end in spans:
            if current_end is None or start > current_end:
                if current_end is not None:
                    total += current_end - current_start
                current_start, current_end = start, end
            else:
                current_end = max(current_end, end)
        if current_end is not None:
            total += current_end - current_start
        return total

    def describe(self) -> list[str]:
        return [f"{window.text()} ({window.label})" if window.label else window.text() for window in self.windows]
