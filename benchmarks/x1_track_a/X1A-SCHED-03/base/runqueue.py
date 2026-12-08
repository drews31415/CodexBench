"""The queue of planned runs, ordered by scheduled time and then by job name."""

import heapq
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class RunRequest:
    job_name: str
    scheduled_for: datetime
    deferred_from: datetime | None = None


class RunQueue:
    def __init__(self):
        self._heap: list[tuple[datetime, str, int, RunRequest]] = []
        self._counter = 0

    def push(self, request: RunRequest) -> None:
        heapq.heappush(self._heap, (request.scheduled_for, request.job_name, self._counter, request))
        self._counter += 1

    def peek(self) -> RunRequest | None:
        return self._heap[0][3] if self._heap else None

    def pop(self) -> RunRequest:
        if not self._heap:
            raise IndexError("pop from an empty run queue")
        return heapq.heappop(self._heap)[3]

    def pop_due(self, now: datetime) -> RunRequest | None:
        """The next request scheduled at or before ``now``, removed from the queue; else ``None``."""
        if self._heap and self._heap[0][0] <= now:
            return heapq.heappop(self._heap)[3]
        return None

    def pending(self, job_name: str | None = None) -> list[RunRequest]:
        """Queued requests in queue order, optionally for one job."""
        return [entry[3] for entry in sorted(self._heap)
                if job_name is None or entry[3].job_name == job_name]

    def discard(self, job_name: str) -> int:
        """Remove every request of one job; return how many were removed."""
        kept = [entry for entry in self._heap if entry[3].job_name != job_name]
        removed = len(self._heap) - len(kept)
        heapq.heapify(kept)
        self._heap = kept
        return removed

    def __len__(self) -> int:
        return len(self._heap)

    def __bool__(self) -> bool:
        return bool(self._heap)
