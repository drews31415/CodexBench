"""Run history: one record per processed run request, in processing order.

Statuses: ``success``, ``failed`` (the command raised), ``timeout`` (the run took longer
than ``timeout_minutes``), ``blocked`` (its concurrency key was held), ``skipped`` (the
run fell in a blackout window) and ``upstream_failed`` (an upstream job had not succeeded).
"""

from dataclasses import dataclass
from datetime import datetime

from timeutil import format_time

SUCCESS = "success"
FAILED = "failed"
TIMEOUT = "timeout"
BLOCKED = "blocked"
SKIPPED = "skipped"
UPSTREAM_FAILED = "upstream_failed"
STATUSES = (SUCCESS, FAILED, TIMEOUT, BLOCKED, SKIPPED, UPSTREAM_FAILED)


@dataclass(frozen=True)
class RunRecord:
    job: str
    scheduled_for: datetime
    status: str
    started: datetime | None = None
    finished: datetime | None = None
    detail: str = ""
    deferred_from: datetime | None = None

    def line(self) -> str:
        text = f"{format_time(self.scheduled_for)} {self.job} {self.status}"
        if self.deferred_from is not None:
            text += f" (deferred from {format_time(self.deferred_from)})"
        if self.detail:
            text += f": {self.detail}"
        return text


class History:
    def __init__(self):
        self._records: list[RunRecord] = []

    def add(self, record: RunRecord) -> RunRecord:
        self._records.append(record)
        return record

    def records(self) -> list[RunRecord]:
        return list(self._records)

    def __len__(self) -> int:
        return len(self._records)

    def for_job(self, name: str) -> list[RunRecord]:
        return [record for record in self._records if record.job == name]

    def last(self, name: str) -> RunRecord | None:
        """The most recently added record of a job."""
        for record in reversed(self._records):
            if record.job == name:
                return record
        return None

    def with_status(self, status: str) -> list[RunRecord]:
        return [record for record in self._records if record.status == status]

    def between(self, start: datetime, end: datetime) -> list[RunRecord]:
        """Records whose scheduled time is in ``[start, end)``, in processing order."""
        return [record for record in self._records if start <= record.scheduled_for < end]

    def success_rate(self, name: str) -> float | None:
        """Share of a job's records that are successes; ``None`` without records."""
        records = self.for_job(name)
        if not records:
            return None
        return sum(1 for record in records if record.status == SUCCESS) / len(records)

    def counts(self) -> dict[str, int]:
        """Number of records per status, in ``STATUSES`` order, statuses without records left out."""
        counts: dict[str, int] = {}
        for record in self._records:
            counts[record.status] = counts.get(record.status, 0) + 1
        known = [status for status in STATUSES if status in counts]
        other = sorted(status for status in counts if status not in STATUSES)
        return {status: counts[status] for status in known + other}

    def to_lines(self) -> list[str]:
        return [record.line() for record in self._records]
