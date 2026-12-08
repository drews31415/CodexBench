"""Job definitions and the job registry.

A job has a unique name (lowercase letters, digits, ``-`` and ``_``), a cron schedule, the
name of the command it runs and options:

* ``concurrency_key`` - runs of jobs that share a key never overlap (see ``locks``);
* ``timeout_minutes`` - a run that reports a longer duration is cut off (see ``executor``);
* ``after`` - names of upstream jobs whose run must have succeeded (see ``scheduler``);
* ``enabled`` and free-form ``tags``.
"""

import re
from dataclasses import dataclass, field, replace

import cronexpr
from sched_errors import CronSyntaxError, JobError

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")


@dataclass(frozen=True)
class Job:
    name: str
    schedule: str
    command: str
    concurrency_key: str | None = None
    timeout_minutes: int | None = None
    after: tuple = ()
    enabled: bool = True
    tags: tuple = ()
    expr: cronexpr.CronExpr = field(default=None, compare=False, repr=False)

    def __post_init__(self):
        if not isinstance(self.name, str) or not NAME.fullmatch(self.name):
            raise JobError(f"bad job name: {self.name!r}")
        if not isinstance(self.command, str) or not self.command:
            raise JobError(f"{self.name}: a command name is required")
        try:
            object.__setattr__(self, "expr", cronexpr.parse(self.schedule))
        except CronSyntaxError as exc:
            raise JobError(f"{self.name}: {exc}") from None
        if self.timeout_minutes is not None:
            if not isinstance(self.timeout_minutes, int) or self.timeout_minutes <= 0:
                raise JobError(f"{self.name}: timeout_minutes must be a positive integer")
        if self.concurrency_key is not None and not str(self.concurrency_key).strip():
            raise JobError(f"{self.name}: empty concurrency key")
        object.__setattr__(self, "after", tuple(self.after))
        object.__setattr__(self, "tags", tuple(sorted(set(self.tags))))
        if self.name in self.after:
            raise JobError(f"{self.name}: a job cannot run after itself")


class JobRegistry:
    def __init__(self):
        self._jobs: dict[str, Job] = {}

    def add(self, job: Job) -> Job:
        if job.name in self._jobs:
            raise JobError(f"duplicate job: {job.name}")
        for upstream in job.after:
            if upstream not in self._jobs:
                raise JobError(f"{job.name}: unknown upstream job {upstream}")
        self._jobs[job.name] = job
        return job

    def get(self, name: str) -> Job:
        try:
            return self._jobs[name]
        except KeyError:
            raise JobError(f"unknown job: {name}") from None

    def __contains__(self, name: str) -> bool:
        return name in self._jobs

    def __len__(self) -> int:
        return len(self._jobs)

    def remove(self, name: str) -> Job:
        job = self.get(name)
        users = self.dependents(name)
        if users:
            raise JobError(f"{name} is needed by {', '.join(users)}")
        del self._jobs[name]
        return job

    def set_enabled(self, name: str, enabled: bool) -> Job:
        job = replace(self.get(name), enabled=enabled)
        self._jobs[name] = job
        return job

    def names(self) -> list[str]:
        return sorted(self._jobs)

    def jobs(self) -> list[Job]:
        return [self._jobs[name] for name in self.names()]

    def enabled(self) -> list[Job]:
        return [job for job in self.jobs() if job.enabled]

    def dependents(self, name: str) -> list[str]:
        """Jobs that list ``name`` in ``after``, by name."""
        return [job.name for job in self.jobs() if name in job.after]

    def with_tag(self, tag: str) -> list[Job]:
        return [job for job in self.jobs() if tag in job.tags]

    def sharing_key(self, key: str) -> list[str]:
        return [job.name for job in self.jobs() if job.concurrency_key == key]
