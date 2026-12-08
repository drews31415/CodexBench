"""X1A-SCHED-02 variants, written from the public task package (task.json, base, public checks)."""

_NEXT_OPEN = '''        window = self.window_at(moment)
        if window is None:
            return moment
        return window.end_on(moment)
'''
_NEXT_OPEN_LOOP = '''        limit = moment + timedelta(days=7)
        current = moment
        window = self.window_at(current)
        while window is not None:
            current = window.end_on(current)
            if current > limit:
                raise SchedError(f"no open minute within 7 days of {moment}")
            window = self.window_at(current)
        return current
'''
_BLACKOUT_IMPORT = "from datetime import date, datetime\n"
_STATUSES = '''UPSTREAM_FAILED = "upstream_failed"
STATUSES = (SUCCESS, FAILED, TIMEOUT, BLOCKED, SKIPPED, UPSTREAM_FAILED)
'''
_STATUSES_NEW = '''UPSTREAM_FAILED = "upstream_failed"
DEFERRED = "deferred"
STATUSES = (SUCCESS, FAILED, TIMEOUT, BLOCKED, SKIPPED, DEFERRED, UPSTREAM_FAILED)
'''
_SKIP = '''        window = self.blackout.window_at(request.scheduled_for)
        if window is not None:
            return self.history.add(RunRecord(job.name, request.scheduled_for, SKIPPED,
                                              detail=f"blackout {window.label}"))
'''
_INIT = '''        self.last_tick = as_time(start)
'''

VARIANTS = [
    {
        "name": "alt-merge-table",
        "kind": "alternative",
        "intent": "A table of (job, time) -> earliest deferred time plus a set of runs already made; next_open loops over windows.",
        "edits": [
            ("blackout.py", _BLACKOUT_IMPORT, "from datetime import date, datetime, timedelta\n"),
            ("blackout.py", _NEXT_OPEN, _NEXT_OPEN_LOOP),
            ("history.py", _STATUSES, _STATUSES_NEW),
            ("scheduler.py", "from history import SKIPPED,", "from history import DEFERRED,"),
            ("scheduler.py", "from runqueue import RunQueue, RunRequest\n",
             "from dataclasses import replace\n\nfrom runqueue import RunQueue, RunRequest\n"),
            ("scheduler.py", _INIT, _INIT + "        self._merged: dict = {}\n        self._ran: set = set()\n"),
            ("scheduler.py", _SKIP, '''        slot = (job.name, request.scheduled_for)
        if slot in self._ran:
            return None
        window = self.blackout.window_at(request.scheduled_for)
        if window is not None:
            opens = self.blackout.next_open(request.scheduled_for)
            origin = request.deferred_from or request.scheduled_for
            target = (job.name, opens)
            if target not in self._merged:
                self.queue.push(RunRequest(job.name, opens, origin))
                self._merged[target] = origin
            else:
                self._merged[target] = min(self._merged[target], origin)
            return self.history.add(RunRecord(job.name, request.scheduled_for, DEFERRED,
                                              detail=f"blackout {window.label}"))
        self._ran.add(slot)
        earliest = self._merged.pop(slot, None)
        if earliest is not None:
            request = replace(request, deferred_from=earliest)
'''),
        ],
    },
    {
        "name": "alt-queue-lookup",
        "kind": "alternative",
        "intent": "Each deferral queues its own request; at run time the earliest origin is read from the queue and the history drops repeats.",
        "edits": [
            ("blackout.py", _BLACKOUT_IMPORT, "from datetime import date, datetime, timedelta\n"),
            ("blackout.py", _NEXT_OPEN, '''        current = moment
        for _ in range(7 * 24 * 60):
            window = self.window_at(current)
            if window is None:
                return current
            current = window.end_on(current)
            if current - moment > timedelta(days=7):
                break
        raise SchedError("no open minute within 7 days")
'''),
            ("history.py", _STATUSES, _STATUSES_NEW),
            ("history.py", "    def with_status(self, status: str)", '''    def ran(self, name: str, scheduled_for) -> bool:
        """Whether a job already has a non-deferred record for this scheduled time."""
        return any(r.job == name and r.scheduled_for == scheduled_for and r.status != DEFERRED
                   for r in self._records)

    def with_status(self, status: str)'''),
            ("scheduler.py", "from history import SKIPPED,", "from history import DEFERRED,"),
            ("scheduler.py", _SKIP, '''        if self.history.ran(job.name, request.scheduled_for):
            return None
        window = self.blackout.window_at(request.scheduled_for)
        if window is not None:
            self.queue.push(RunRequest(job.name, self.blackout.next_open(request.scheduled_for),
                                       request.deferred_from or request.scheduled_for))
            return self.history.add(RunRecord(job.name, request.scheduled_for, DEFERRED,
                                              detail=f"blackout {window.label}"))
        origins = [r.deferred_from for r in self.queue.pending(job.name)
                   if r.scheduled_for == request.scheduled_for and r.deferred_from is not None]
        if request.deferred_from is not None:
            origins.append(request.deferred_from)
        if origins:
            request = RunRequest(job.name, request.scheduled_for, min(origins))
'''),
        ],
    },
    {
        "name": "partial-no-merge",
        "kind": "partial",
        "intent": "Defers every run on its own. Violates: deferred runs and the regular run at the open time are merged.",
        "edits": [
            ("blackout.py", _BLACKOUT_IMPORT, "from datetime import date, datetime, timedelta\n"),
            ("blackout.py", _NEXT_OPEN, _NEXT_OPEN_LOOP),
            ("history.py", _STATUSES, _STATUSES_NEW),
            ("scheduler.py", "from history import SKIPPED,", "from history import DEFERRED,"),
            ("scheduler.py", _SKIP, '''        window = self.blackout.window_at(request.scheduled_for)
        if window is not None:
            self.queue.push(RunRequest(job.name, self.blackout.next_open(request.scheduled_for),
                                       request.scheduled_for))
            return self.history.add(RunRecord(job.name, request.scheduled_for, DEFERRED,
                                              detail=f"blackout {window.label}"))
'''),
        ],
    },
    {
        "name": "partial-single-jump",
        "kind": "partial",
        "intent": "Defers and merges but keeps the single-window next_open. Violates: chained windows are skipped.",
        "edits": [
            ("history.py", _STATUSES, _STATUSES_NEW),
            ("scheduler.py", "from history import SKIPPED,", "from history import DEFERRED,"),
            ("scheduler.py", "from runqueue import RunQueue, RunRequest\n",
             "from dataclasses import replace\n\nfrom runqueue import RunQueue, RunRequest\n"),
            ("scheduler.py", _INIT, _INIT + "        self._merged: dict = {}\n        self._ran: set = set()\n"),
            ("scheduler.py", _SKIP, '''        slot = (job.name, request.scheduled_for)
        if slot in self._ran:
            return None
        window = self.blackout.window_at(request.scheduled_for)
        if window is not None:
            opens = self.blackout.next_open(request.scheduled_for)
            target = (job.name, opens)
            if target not in self._merged:
                self.queue.push(RunRequest(job.name, opens, request.scheduled_for))
                self._merged[target] = request.scheduled_for
            return self.history.add(RunRecord(job.name, request.scheduled_for, DEFERRED,
                                              detail=f"blackout {window.label}"))
        self._ran.add(slot)
        if slot in self._merged:
            request = replace(request, deferred_from=self._merged.pop(slot))
'''),
        ],
    },
    {
        "name": "partial-status-not-registered",
        "kind": "partial",
        "intent": "Uses a literal 'deferred' status without adding it to history.STATUSES. Violates: DEFERRED follows SKIPPED in STATUSES.",
        "edits": [
            ("blackout.py", _BLACKOUT_IMPORT, "from datetime import date, datetime, timedelta\n"),
            ("blackout.py", _NEXT_OPEN, _NEXT_OPEN_LOOP),
            ("scheduler.py", "from runqueue import RunQueue, RunRequest\n",
             "from dataclasses import replace\n\nfrom runqueue import RunQueue, RunRequest\n"),
            ("scheduler.py", _INIT, _INIT + "        self._merged: dict = {}\n        self._ran: set = set()\n"),
            ("scheduler.py", _SKIP, '''        slot = (job.name, request.scheduled_for)
        if slot in self._ran:
            return None
        window = self.blackout.window_at(request.scheduled_for)
        if window is not None:
            opens = self.blackout.next_open(request.scheduled_for)
            target = (job.name, opens)
            if target not in self._merged:
                self.queue.push(RunRequest(job.name, opens, request.scheduled_for))
                self._merged[target] = request.scheduled_for
            return self.history.add(RunRecord(job.name, request.scheduled_for, "deferred",
                                              detail=f"blackout {window.label}"))
        self._ran.add(slot)
        if slot in self._merged:
            request = replace(request, deferred_from=self._merged.pop(slot))
'''),
        ],
    },
]
