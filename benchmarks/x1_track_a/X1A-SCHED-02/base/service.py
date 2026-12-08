"""``SchedulerService``: the registry, blackout calendar, locks, history, executor and
scheduler wired together behind one object.
"""

from blackout import BlackoutCalendar
from executor import Executor
from history import History
from jobs import Job, JobRegistry
from locks import LockTable
from planner import upcoming
from scheduler import Scheduler
from sched_errors import JobError
from timeutil import add_minutes, as_time, format_time


class SchedulerService:
    def __init__(self, start, commands=None):
        self.registry = JobRegistry()
        self.history = History()
        self.locks = LockTable()
        self.blackout = BlackoutCalendar()
        self.commands = dict(commands or {})
        self.executor = Executor(self.registry, self.commands, self.locks, self.history)
        self.scheduler = Scheduler(self.registry, self.executor, self.history, self.blackout, start)

    def command(self, name: str, function) -> None:
        """Register (or replace) a command."""
        if not callable(function):
            raise JobError(f"command {name} is not callable")
        self.commands[name] = function

    def add_job(self, name: str, schedule: str, command: str, **options) -> Job:
        if command not in self.commands:
            raise JobError(f"{name}: unknown command {command}")
        return self.registry.add(Job(name, schedule, command, **options))

    def remove_job(self, name: str) -> Job:
        job = self.registry.remove(name)
        self.scheduler.queue.discard(name)
        return job

    def pause(self, name: str) -> Job:
        return self.registry.set_enabled(name, False)

    def resume(self, name: str) -> Job:
        return self.registry.set_enabled(name, True)

    def add_blackout(self, text: str, label: str = ""):
        return self.blackout.add(text, label)

    def tick(self, now) -> list:
        return self.scheduler.tick(now)

    def run_until(self, end, step_minutes: int = 60) -> list:
        """Tick in steps of ``step_minutes`` up to ``end``; return every record produced."""
        end = as_time(end)
        produced = []
        moment = self.scheduler.last_tick
        while moment < end:
            moment = min(add_minutes(moment, step_minutes), end)
            produced.extend(self.tick(moment))
        return produced

    def upcoming(self, count: int = 5, after=None) -> list[tuple[str, str]]:
        start = as_time(after) if after is not None else self.scheduler.last_tick
        return [(format_time(moment), name) for moment, name in upcoming(self.registry.enabled(), start, count)]

    def status(self, name: str) -> dict:
        job = self.registry.get(name)
        last = self.history.last(name)
        return {
            "job": name,
            "enabled": job.enabled,
            "last_status": last.status if last else None,
            "last_run": format_time(last.scheduled_for) if last else None,
            "next_run": format_time(job.expr.next_after(self.scheduler.last_tick)) if job.enabled else None,
        }

    def next_open(self, moment) -> str:
        return format_time(self.blackout.next_open(as_time(moment)))

    def locks_held(self, now=None) -> list[str]:
        return self.locks.held(as_time(now) if now is not None else self.scheduler.last_tick)

    def summary(self) -> dict:
        """Job count, queued requests and history counts per status."""
        return {"jobs": len(self.registry), "queued": len(self.scheduler.queue), "runs": self.history.counts()}

    def report(self) -> str:
        return "\n".join(self.history.to_lines())
