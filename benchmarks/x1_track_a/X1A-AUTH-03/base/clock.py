"""Deterministic time source.

All modules take a clock object with a ``now()`` method returning whole seconds since the
epoch. Tests use :class:`ManualClock` so that expiry and lockout are reproducible.
"""


class ManualClock:
    """A clock that only moves when told to."""

    def __init__(self, start: int = 1_700_000_000):
        if not isinstance(start, int) or start < 0:
            raise ValueError("start must be a non-negative integer")
        self._now = start

    def now(self) -> int:
        return self._now

    def advance(self, seconds: int) -> int:
        """Move forward by ``seconds`` (which may be zero) and return the new time."""
        if not isinstance(seconds, int) or seconds < 0:
            raise ValueError("seconds must be a non-negative integer")
        self._now += seconds
        return self._now

    def set(self, value: int) -> None:
        """Jump to an absolute time. Going backwards is not allowed."""
        if not isinstance(value, int) or value < self._now:
            raise ValueError("the clock cannot go backwards")
        self._now = value
