"""Run one job: take its concurrency lock, call its command and record the outcome.

A command is a callable that receives a ``RunContext`` and returns the run's duration in
whole minutes (``None`` means 0); raising an exception makes the run ``failed``. Runs are
simulated: a run starts at its scheduled time and finishes ``duration`` minutes later.
"""

from dataclasses import dataclass
from datetime import datetime

from history import BLOCKED, FAILED, SUCCESS, TIMEOUT, RunRecord
from sched_errors import JobError
from timeutil import add_minutes, format_time


@dataclass(frozen=True)
class RunContext:
    job: str
    scheduled_for: datetime
    deferred_from: datetime | None = None


def lock_owner(job_name: str, scheduled_for: datetime) -> str:
    """The lock owner name of one run."""
    return f"{job_name}@{format_time(scheduled_for)}"


class Executor:
    def __init__(self, registry, commands: dict, locks, history):
        self.registry = registry
        self.commands = commands
        self.locks = locks
        self.history = history

    def execute(self, request) -> RunRecord:
        job = self.registry.get(request.job_name)
        at = request.scheduled_for
        command = self.commands.get(job.command)
        if command is None:
            raise JobError(f"{job.name}: unknown command {job.command}")
        key = job.concurrency_key
        owner = lock_owner(job.name, at)
        if key is not None and not self.locks.acquire(key, owner, at):
            holder = self.locks.holder(key, at)
            return self._record(job, request, BLOCKED, None, None, f"{key} held by {holder}")
        context = RunContext(job.name, at, request.deferred_from)
        try:
            minutes = _duration(command(context))
        except Exception as exc:
            return self._record(job, request, FAILED, at, at, f"{type(exc).__name__}: {exc}")
        if job.timeout_minutes is not None and minutes > job.timeout_minutes:
            end = add_minutes(at, job.timeout_minutes)
            return self._record(job, request, TIMEOUT, at, end, f"stopped after {job.timeout_minutes} min")
        finish = add_minutes(at, minutes)
        if key is not None:
            self.locks.hold_until(key, owner, finish)
        return self._record(job, request, SUCCESS, at, finish, f"{minutes} min")

    def _record(self, job, request, status, started, finished, detail) -> RunRecord:
        return self.history.add(RunRecord(job.name, request.scheduled_for, status, started, finished,
                                          detail, request.deferred_from))


def _duration(value) -> int:
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"a command must return a non-negative number of minutes, not {value!r}")
    return value
