"""The scheduler: plan runs from cron schedules and process them in time order.

``tick(now)`` plans every enabled job's runs in ``(last tick, now]``, then processes the
queued requests that are due, ordered by scheduled time and then job name. Processing a
request checks, in this order: the job still exists (else the request is dropped), the
blackout windows, the upstream jobs, and then hands the request to the executor.
"""

from datetime import datetime

from history import SKIPPED, SUCCESS, UPSTREAM_FAILED, RunRecord
from planner import occurrences
from runqueue import RunQueue, RunRequest
from sched_errors import SchedError
from timeutil import as_time


class Scheduler:
    def __init__(self, registry, executor, history, blackout, start):
        self.registry = registry
        self.executor = executor
        self.history = history
        self.blackout = blackout
        self.queue = RunQueue()
        self.last_tick = as_time(start)

    def plan(self, start: datetime, end: datetime) -> int:
        """Queue the runs of enabled jobs in ``(start, end]``; return how many were queued."""
        planned = 0
        for job in self.registry.enabled():
            for moment in occurrences(job.expr, start, end):
                self.queue.push(RunRequest(job.name, moment))
                planned += 1
        return planned

    def tick(self, now) -> list[RunRecord]:
        """Advance to ``now``; return the records produced, in processing order."""
        now = as_time(now)
        if now < self.last_tick:
            raise SchedError("time cannot go backwards")
        self.plan(self.last_tick, now)
        self.last_tick = now
        produced: list[RunRecord] = []
        while True:
            request = self.queue.pop_due(now)
            if request is None:
                break
            record = self._process(request)
            if record is not None:
                produced.append(record)
        return produced

    def _process(self, request: RunRequest) -> RunRecord | None:
        if request.job_name not in self.registry:
            return None
        job = self.registry.get(request.job_name)
        window = self.blackout.window_at(request.scheduled_for)
        if window is not None:
            return self.history.add(RunRecord(job.name, request.scheduled_for, SKIPPED,
                                              detail=f"blackout {window.label}"))
        for upstream in job.after:
            last = self.history.last(upstream)
            if last is None or last.status != SUCCESS:
                return self.history.add(RunRecord(job.name, request.scheduled_for, UPSTREAM_FAILED,
                                                  detail=upstream))
        return self.executor.execute(request)

    def pending(self) -> list[RunRequest]:
        return self.queue.pending()
