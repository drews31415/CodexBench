"""X1A-SCHED-04 variants, written from the public task package (task.json, base, public checks)."""

_LOOP = '''        while True:
            request = self.queue.pop_due(now)
            if request is None:
                break
            record = self._process(request)
            if record is not None:
                produced.append(record)
        return produced
'''
_CHECK = '''        for upstream in job.after:
            last = self.history.last(upstream)
            if last is None or last.status != SUCCESS:
'''
_CHECK_FIND = '''        for upstream in job.after:
            found = self.history.find(upstream, request.scheduled_for)
            if found is None or found.status != SUCCESS:
'''
_FIND = '''    def with_status(self, status: str)'''
_FIND_NEW = '''    def find(self, name: str, scheduled_for) -> RunRecord | None:
        """The most recently added record of a job for one scheduled time."""
        for record in reversed(self._records):
            if record.job == name and record.scheduled_for == scheduled_for:
                return record
        return None

    def with_status(self, status: str)'''

VARIANTS = [
    {
        "name": "alt-slot-batches",
        "kind": "alternative",
        "intent": "Pop every request of the earliest due time as a batch and process it in Kahn order with the smallest name first.",
        "edits": [
            ("history.py", _FIND, _FIND_NEW),
            ("runqueue.py", "    def pending(self", '''    def pop_slot(self, now: datetime) -> list[RunRequest]:
        """Every request of the earliest scheduled time, if that time is at or before ``now``."""
        if not self._heap or self._heap[0][0] > now:
            return []
        moment = self._heap[0][0]
        batch = []
        while self._heap and self._heap[0][0] == moment:
            batch.append(heapq.heappop(self._heap)[3])
        return batch

    def pending(self'''),
            ("scheduler.py", _LOOP, '''        while True:
            batch = self.queue.pop_slot(now)
            if not batch:
                break
            for request in self._slot_order(batch):
                record = self._process(request)
                if record is not None:
                    produced.append(record)
        return produced

    def _slot_order(self, batch: list[RunRequest]) -> list[RunRequest]:
        waiting = sorted(batch, key=lambda request: request.job_name)
        names = {request.job_name for request in waiting}
        done: set = set()
        ordered = []
        while waiting:
            for index, request in enumerate(waiting):
                after = self.registry.get(request.job_name).after if request.job_name in self.registry else ()
                if all(upstream in done or upstream not in names for upstream in after):
                    break
            else:
                index = 0
            request = waiting.pop(index)
            done.add(request.job_name)
            ordered.append(request)
        return ordered
'''),
            ("scheduler.py", _CHECK, _CHECK_FIND),
        ],
    },
    {
        "name": "alt-ready-pop",
        "kind": "alternative",
        "intent": "The queue pops the first due request whose job is ready; the scheduler names the jobs still waiting for a same-time upstream.",
        "edits": [
            ("history.py", _FIND, '''    def find(self, name: str, scheduled_for) -> RunRecord | None:
        matches = [r for r in self._records if r.job == name and r.scheduled_for == scheduled_for]
        return matches[-1] if matches else None

    def with_status(self, status: str)'''),
            ("runqueue.py", "    def pending(self", '''    def pop_due_ready(self, now: datetime, ready) -> RunRequest | None:
        """Like ``pop_due`` but, among requests of the earliest due time, the first (by job name)
        for which ``ready(request, same_time_requests)`` is true; the first one if none is."""
        if not self._heap or self._heap[0][0] > now:
            return None
        moment = self._heap[0][0]
        slot = sorted(entry for entry in self._heap if entry[0] == moment)
        requests = [entry[3] for entry in slot]
        chosen = next((entry for entry in slot if ready(entry[3], requests)), slot[0])
        self._heap.remove(chosen)
        heapq.heapify(self._heap)
        return chosen[3]

    def pending(self'''),
            ("scheduler.py", "            request = self.queue.pop_due(now)\n",
             "            request = self.queue.pop_due_ready(now, self._ready)\n"),
            ("scheduler.py", "    def _process(self, request: RunRequest)", '''    def _ready(self, request: RunRequest, same_time: list) -> bool:
        if request.job_name not in self.registry:
            return True
        waiting = {other.job_name for other in same_time if other is not request}
        return not any(upstream in waiting for upstream in self.registry.get(request.job_name).after)

    def _process(self, request: RunRequest)'''),
            ("scheduler.py", _CHECK, _CHECK_FIND),
        ],
    },
    {
        "name": "partial-find-only",
        "kind": "partial",
        "intent": "Checks the upstream success for the same time but keeps name order inside a time. Violates: upstreams run first.",
        "edits": [
            ("history.py", _FIND, _FIND_NEW),
            ("scheduler.py", _CHECK, _CHECK_FIND),
        ],
    },
    {
        "name": "partial-depth-rank",
        "kind": "partial",
        "intent": "Orders a time by dependency depth, then name. Violates: the smallest ready name goes first (a, c, b, d).",
        "edits": [
            ("history.py", _FIND, _FIND_NEW),
            ("runqueue.py", "    def pending(self", '''    def pop_slot(self, now: datetime) -> list[RunRequest]:
        if not self._heap or self._heap[0][0] > now:
            return []
        moment = self._heap[0][0]
        batch = []
        while self._heap and self._heap[0][0] == moment:
            batch.append(heapq.heappop(self._heap)[3])
        return batch

    def pending(self'''),
            ("scheduler.py", _LOOP, '''        while True:
            batch = self.queue.pop_slot(now)
            if not batch:
                break
            for request in sorted(batch, key=lambda r: (self._depth(r.job_name), r.job_name)):
                record = self._process(request)
                if record is not None:
                    produced.append(record)
        return produced

    def _depth(self, name: str) -> int:
        if name not in self.registry:
            return 0
        after = self.registry.get(name).after
        return 1 + max(self._depth(upstream) for upstream in after) if after else 0
'''),
            ("scheduler.py", _CHECK, _CHECK_FIND),
        ],
    },
    {
        "name": "partial-last-unmet-upstream",
        "kind": "partial",
        "intent": "Orders and checks correctly but names the last unmet upstream in the detail. Violates: detail is the first unmet upstream in after order.",
        "edits": [
            ("history.py", _FIND, _FIND_NEW),
            ("runqueue.py", "    def pending(self", '''    def pop_slot(self, now: datetime) -> list[RunRequest]:
        if not self._heap or self._heap[0][0] > now:
            return []
        moment = self._heap[0][0]
        batch = []
        while self._heap and self._heap[0][0] == moment:
            batch.append(heapq.heappop(self._heap)[3])
        return batch

    def pending(self'''),
            ("scheduler.py", _LOOP, '''        while True:
            batch = sorted(self.queue.pop_slot(now), key=lambda r: r.job_name)
            if not batch:
                break
            done: set = set()
            names = {r.job_name for r in batch}
            while batch:
                pick = next((r for r in batch if r.job_name not in self.registry or all(
                    u in done or u not in names for u in self.registry.get(r.job_name).after)), batch[0])
                batch.remove(pick)
                done.add(pick.job_name)
                record = self._process(pick)
                if record is not None:
                    produced.append(record)
        return produced
'''),
            ("scheduler.py", _CHECK + '''                return self.history.add(RunRecord(job.name, request.scheduled_for, UPSTREAM_FAILED,
                                                  detail=upstream))
''', '''        unmet = [u for u in job.after if (self.history.find(u, request.scheduled_for) is None
                                          or self.history.find(u, request.scheduled_for).status != SUCCESS)]
        if unmet:
            return self.history.add(RunRecord(job.name, request.scheduled_for, UPSTREAM_FAILED,
                                              detail=unmet[-1]))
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
        "name": 'alt-independent-slot-rescan',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): RunQueue.pop_slot takes every request of the earliest due time; slot_order rescans the name-sorted slot and takes the first request with no upstream left in it; upstream checks use History.find (an index of the latest record per job and scheduled time) and need a success at the same time; detail is the first such upstream in after order.',
        "edits": [
            ('history.py',
             '        self._records: list[RunRecord] = []\n\n',
             '        self._records: list[RunRecord] = []\n        self._latest_by_slot: dict[tuple[str, datetime], RunRecord] = {}\n\n'),
            ('history.py',
             '        self._records.append(record)\n        return record\n',
             '        self._records.append(record)\n        self._latest_by_slot[(record.job, record.scheduled_for)] = record\n        return record\n'),
            ('history.py',
             '        return record\n\n',
             '        return record\n\n    def find(self, name: str, scheduled_for: datetime) -> RunRecord | None:\n        """The most recently added record of a job for one scheduled time; ``None`` without one."""\n        return self._latest_by_slot.get((name, scheduled_for))\n\n'),
            ('runqueue.py',
             '\n    def pending(self, job_name: str | None = None) -> list[RunRequest]:\n',
             '\n    def pop_slot(self, now: datetime) -> list[RunRequest]:\n        """Every request at the earliest queued time, if that time is at or before ``now``.\n\n        The requests are removed and returned in queue order; ``[]`` when nothing is due.\n        """\n        if not self._heap or self._heap[0][0] > now:\n            return []\n        moment = self._heap[0][0]\n        slot = []\n        while self._heap and self._heap[0][0] == moment:\n            slot.append(heapq.heappop(self._heap)[3])\n        return slot\n\n    def pending(self, job_name: str | None = None) -> list[RunRequest]:\n'),
            ('scheduler.py',
             'queued requests that are due, ordered by scheduled time and then job name. Processing a\nrequest checks, in this order: the job still exists (else the request is dropped), the\nblackout windows, the upstream jobs, and then hands the request to the executor.\n',
             'queued requests that are due, one scheduled time at a time. Within a time the next request\nis the first, in job name order, of those whose upstream jobs have no unprocessed request at\nthat time (see ``slot_order``). Processing a request checks, in this order: the job still\nexists (else the request is dropped), the blackout windows, the upstream jobs (each needs a\n``success`` record for the same scheduled time), and then hands the request to the executor.\n'),
            ('scheduler.py',
             'from timeutil import as_time\n\n',
             'from timeutil import as_time\n\n\ndef slot_order(requests, upstreams_of) -> list:\n    """Order the requests of one scheduled time.\n\n    Repeatedly take, scanning in job name order, the first request whose job has no upstream\n    among the requests not taken yet. ``upstreams_of(name)`` gives a job\'s upstream names.\n    """\n    waiting = sorted(requests, key=lambda request: request.job_name)\n    ordered = []\n    while waiting:\n        names = [request.job_name for request in waiting]\n        pick = next((index for index, request in enumerate(waiting)\n                     if not any(up in names for up in upstreams_of(request.job_name))), 0)\n        ordered.append(waiting.pop(pick))\n    return ordered\n\n'),
            ('scheduler.py',
             '            request = self.queue.pop_due(now)\n            if request is None:\n',
             '            slot = self.queue.pop_slot(now)\n            if not slot:\n'),
            ('scheduler.py',
             '            record = self._process(request)\n            if record is not None:\n                produced.append(record)\n',
             '            for request in slot_order(slot, self._upstreams_of):\n                record = self._process(request)\n                if record is not None:\n                    produced.append(record)\n'),
            ('scheduler.py',
             '        return produced\n\n',
             '        return produced\n\n    def _upstreams_of(self, name: str) -> tuple:\n        return self.registry.get(name).after if name in self.registry else ()\n\n'),
            ('scheduler.py',
             '            last = self.history.last(upstream)\n            if last is None or last.status != SUCCESS:\n',
             '            same_time = self.history.find(upstream, request.scheduled_for)\n            if same_time is None or same_time.status != SUCCESS:\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
