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


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-carry-map',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): next_open walks per-day joined closed spans (touching/overlapping windows merged, a span ending at 24:00 continues on the next day) and raises SchedError past 7 days; DEFERRED after SKIPPED; the scheduler records deferred, pushes one request per (job, new time) and keeps a carry map of the earliest original time, absorbing other requests of that job and time when the first one is processed; upstream and lock checks run at the new time.',
        "edits": [
            ('blackout.py',
             'window never crosses midnight; use two windows instead.\n',
             'window never crosses midnight; use two windows instead. ``next_open`` treats touching and\noverlapping windows, and a window ending at ``24:00`` followed by one starting at ``00:00``\nthe next day, as one closed stretch.\n'),
            ('blackout.py',
             '\nfrom dataclasses import dataclass\n',
             '\nOPEN_SEARCH_DAYS = 7\n\n\nfrom dataclasses import dataclass\n'),
            ('blackout.py',
             'from datetime import date, datetime\n',
             'from datetime import date, datetime, timedelta\n'),
            ('blackout.py',
             '\n    def next_open(self, moment: datetime) -> datetime:\n',
             '\n    def closed_spans(self, day: date) -> list[tuple[int, int]]:\n        """The windows of ``day`` as sorted ``(start, end)`` spans, touching ones joined."""\n        joined: list[list[int]] = []\n        for start, end in sorted((w.start, w.end) for w in self.windows if w.applies_on(day)):\n            if joined and start <= joined[-1][1]:\n                joined[-1][1] = max(joined[-1][1], end)\n            else:\n                joined.append([start, end])\n        return [(start, end) for start, end in joined]\n\n    def next_open(self, moment: datetime) -> datetime:\n'),
            ('blackout.py',
             '        """The first minute at or after ``moment`` that is outside every window."""\n        window = self.window_at(moment)\n        if window is None:\n            return moment\n        return window.end_on(moment)\n',
             '        """The first minute at or after ``moment`` that is outside every window.\n\n        Raises ``SchedError`` when every minute of the next ``OPEN_SEARCH_DAYS`` days is closed.\n        """\n        limit = moment + timedelta(days=OPEN_SEARCH_DAYS)\n        current = moment\n        while current <= limit:\n            minute = minute_of_day(current)\n            span_end = next((end for start, end in self.closed_spans(current.date())\n                             if start <= minute < end), None)\n            if span_end is None:\n                return current\n            # a joined span ends at an open minute, or at midnight where the next day decides\n            current = at_minute_of_day(current.date(), span_end)\n        raise SchedError(f"no open minute within {OPEN_SEARCH_DAYS} days of {moment.isoformat()}")\n'),
            ('history.py',
             'than ``timeout_minutes``), ``blocked`` (its concurrency key was held), ``skipped`` (the\nrun fell in a blackout window) and ``upstream_failed`` (an upstream job had not succeeded).\n',
             'than ``timeout_minutes``), ``blocked`` (its concurrency key was held), ``skipped``,\n``deferred`` (the run fell in a blackout window and was moved to the next open minute) and\n``upstream_failed`` (an upstream job had not succeeded).\n'),
            ('history.py',
             'SKIPPED = "skipped"\nUPSTREAM_FAILED = "upstream_failed"\n',
             'SKIPPED = "skipped"\nDEFERRED = "deferred"\nUPSTREAM_FAILED = "upstream_failed"\n'),
            ('history.py',
             'STATUSES = (SUCCESS, FAILED, TIMEOUT, BLOCKED, SKIPPED, UPSTREAM_FAILED)\n',
             'STATUSES = (SUCCESS, FAILED, TIMEOUT, BLOCKED, SKIPPED, DEFERRED, UPSTREAM_FAILED)\n'),
            ('scheduler.py',
             'blackout windows, the upstream jobs, and then hands the request to the executor.\n"""\n',
             'blackout windows, the upstream jobs, and then hands the request to the executor.\n\nA request inside a blackout window is recorded as ``deferred`` and queued again at the\ncalendar\'s next open minute. The scheduler remembers, per job and new time, the earliest\noriginal time moved there; the first request of that job processed at that time runs with\nit as ``deferred_from`` and the other requests of the job at that time are absorbed.\n"""\n'),
            ('scheduler.py',
             'from history import SKIPPED, SUCCESS, UPSTREAM_FAILED, RunRecord\n',
             'from history import DEFERRED, SUCCESS, UPSTREAM_FAILED, RunRecord\n'),
            ('scheduler.py',
             '        self.last_tick = as_time(start)\n\n',
             '        self.last_tick = as_time(start)\n        self._carried: dict[tuple[str, datetime], datetime] = {}\n        self._absorbed: set[tuple[str, datetime]] = set()\n\n'),
            ('scheduler.py',
             '                produced.append(record)\n        return produced\n',
             '                produced.append(record)\n        self._absorbed = {key for key in self._absorbed if key[1] > now}\n        return produced\n'),
            ('scheduler.py',
             '        return produced\n\n',
             '        return produced\n\n    def _defer(self, request: RunRequest, window) -> RunRecord:\n        record = self.history.add(RunRecord(request.job_name, request.scheduled_for, DEFERRED,\n                                            detail=f"blackout {window.label}"))\n        origin = request.deferred_from or request.scheduled_for\n        stale = self._carried.pop((request.job_name, request.scheduled_for), None)\n        if stale is not None:\n            origin = min(origin, stale)  # a window added later closed the time it was moved to\n        key = (request.job_name, self.blackout.next_open(request.scheduled_for))\n        earliest = self._carried.get(key)\n        if earliest is None:\n            self.queue.push(RunRequest(key[0], key[1], origin))\n        self._carried[key] = origin if earliest is None else min(earliest, origin)\n        return record\n\n    def _carried_twin_queued(self, key) -> bool:\n        return any(other.scheduled_for == key[1] and other.deferred_from is not None\n                   for other in self.queue.pending(key[0]))\n\n    def _claim(self, request: RunRequest) -> RunRequest | None:\n        """The request to run for its job and time, or ``None`` when an earlier one ran for it."""\n        key = (request.job_name, request.scheduled_for)\n        if key in self._absorbed:\n            return None\n        if key not in self._carried:\n            return request\n        if request.deferred_from is None and not self._carried_twin_queued(key):\n            del self._carried[key]  # the deferred twin was discarded with its job\n            return request\n        self._absorbed.add(key)\n        return RunRequest(request.job_name, request.scheduled_for, self._carried.pop(key))\n\n'),
            ('scheduler.py',
             '            return self.history.add(RunRecord(job.name, request.scheduled_for, SKIPPED,\n                                              detail=f"blackout {window.label}"))\n',
             '            return self._defer(request, window)\n        request = self._claim(request)\n        if request is None:\n            return None\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
