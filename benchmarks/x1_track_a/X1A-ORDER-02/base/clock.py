"""Deterministic clock: whole seconds, moves only when told to."""


class ManualClock:
    def __init__(self, start: int = 1_700_000_000):
        if not isinstance(start, int) or start < 0:
            raise ValueError("start must be a non-negative integer")
        self._now = start

    def now(self) -> int:
        return self._now

    def advance(self, seconds: int) -> int:
        if not isinstance(seconds, int) or seconds < 0:
            raise ValueError("seconds must be a non-negative integer")
        self._now += seconds
        return self._now
