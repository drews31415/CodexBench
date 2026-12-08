"""X1A-SCHED-03 variants, written from the public task package (task.json, base, public checks)."""

_ACTIVE = '''        return self.expires is None or now <= self.expires
'''
_RUN = '''        context = RunContext(job.name, at, request.deferred_from)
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
'''

VARIANTS = [
    {
        "name": "alt-single-exit",
        "kind": "alternative",
        "intent": "Work out status and end time first, then settle the lock in one place before recording.",
        "edits": [
            ("locks.py", _ACTIVE, "        return self.expires is None or now < self.expires\n"),
            ("executor.py", _RUN, '''        context = RunContext(job.name, at, request.deferred_from)
        try:
            minutes = _duration(command(context))
        except Exception as exc:
            status, end, detail = FAILED, at, f"{type(exc).__name__}: {exc}"
            hold = None
        else:
            if job.timeout_minutes is not None and minutes > job.timeout_minutes:
                end = add_minutes(at, job.timeout_minutes)
                status, detail = TIMEOUT, f"stopped after {job.timeout_minutes} min"
            else:
                end = add_minutes(at, minutes)
                status, detail = SUCCESS, f"{minutes} min"
            hold = end
        if key is not None:
            if hold is None:
                self.locks.release(key, owner)
            else:
                self.locks.hold_until(key, owner, hold)
        return self._record(job, request, status, at, end, detail)
'''),
        ],
    },
    {
        "name": "alt-branch-each-path",
        "kind": "alternative",
        "intent": "Give the lock back on each early-return path; Lease.active compares with the end time the other way round.",
        "edits": [
            ("locks.py", _ACTIVE, "        return self.expires is None or self.expires > now\n"),
            ("executor.py", '''        except Exception as exc:
            return self._record(job, request, FAILED, at, at, f"{type(exc).__name__}: {exc}")''',
             '''        except Exception as exc:
            if key is not None:
                self.locks.release(key, owner)
            return self._record(job, request, FAILED, at, at, f"{type(exc).__name__}: {exc}")'''),
            ("executor.py", '''            end = add_minutes(at, job.timeout_minutes)
            return''', '''            end = add_minutes(at, job.timeout_minutes)
            if key is not None:
                self.locks.hold_until(key, owner, end)
            return'''),
        ],
    },
    {
        "name": "partial-failure-only",
        "kind": "partial",
        "intent": "Releases after an exception but leaves timed-out runs holding an open lease. Violates: timeout holds until the cut-off.",
        "edits": [
            ("locks.py", _ACTIVE, "        return self.expires is None or now < self.expires\n"),
            ("executor.py", '''        except Exception as exc:
            return self._record''', '''        except Exception as exc:
            if key is not None:
                self.locks.release(key, owner)
            return self._record'''),
        ],
    },
    {
        "name": "partial-boundary-only",
        "kind": "partial",
        "intent": "Makes the lease end exclusive but never gives back locks of failed runs. Violates: every lock is given back.",
        "edits": [("locks.py", _ACTIVE, "        return self.expires is None or now < self.expires\n")],
    },
    {
        "name": "partial-timeout-releases-early",
        "kind": "partial",
        "intent": "Releases the lock at the start of a timed-out run instead of holding it to the cut-off. Violates: timeout holds until start + timeout.",
        "edits": [
            ("locks.py", _ACTIVE, "        return self.expires is None or now < self.expires\n"),
            ("executor.py", '''        except Exception as exc:
            return self._record''', '''        except Exception as exc:
            if key is not None:
                self.locks.release(key, owner)
            return self._record'''),
            ("executor.py", '''            end = add_minutes(at, job.timeout_minutes)
            return''', '''            end = add_minutes(at, job.timeout_minutes)
            if key is not None:
                self.locks.release(key, owner)
            return'''),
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
        "name": 'alt-independent-settle-once',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): a _Claim object settles a taken lock exactly once; success and timeout keep it until finish / start + timeout_minutes, and a try/finally gives it back for every other ending (raised or invalid minutes); Lease.active is expires > now, so acquire, holder, held and expire share the exclusive end.',
        "edits": [
            ('executor.py',
             'simulated: a run starts at its scheduled time and finishes ``duration`` minutes later.\n"""\n',
             'simulated: a run starts at its scheduled time and finishes ``duration`` minutes later.\n\nA run that takes its concurrency lock always settles it: a success holds it until the run\nfinished, a timeout until the cut-off (start + ``timeout_minutes``), and a failure gives it\nback at once.\n"""\n'),
            ('executor.py',
             '    deferred_from: datetime | None = None\n\n',
             '    deferred_from: datetime | None = None\n\n\nclass _Claim:\n    """A taken concurrency lock that must be settled exactly once."""\n\n    def __init__(self, locks, key, owner):\n        self.locks, self.key, self.owner = locks, key, owner\n        self.settled = key is None\n\n    def keep_until(self, end: datetime) -> None:\n        if not self.settled:\n            self.locks.hold_until(self.key, self.owner, end)\n            self.settled = True\n\n    def give_back(self) -> None:\n        if not self.settled:\n            self.locks.release(self.key, self.owner)\n            self.settled = True\n\n'),
            ('executor.py',
             '            return self._record(job, request, BLOCKED, None, None, f"{key} held by {holder}")\n        context = RunContext(job.name, at, request.deferred_from)\n',
             '            return self._record(job, request, BLOCKED, None, None, f"{key} held by {holder}")\n        claim = _Claim(self.locks, key, owner)\n        try:\n            return self._run(job, request, command, claim)\n        finally:\n            claim.give_back()  # no-op unless the run ended without keeping the lock\n\n    def _run(self, job, request, command, claim) -> RunRecord:\n        at = request.scheduled_for\n        context = RunContext(job.name, at, request.deferred_from)\n'),
            ('executor.py',
             '            end = add_minutes(at, job.timeout_minutes)\n            return self._record(job, request, TIMEOUT, at, end, f"stopped after {job.timeout_minutes} min")\n',
             '            end = add_minutes(at, job.timeout_minutes)\n            claim.keep_until(end)\n            return self._record(job, request, TIMEOUT, at, end, f"stopped after {job.timeout_minutes} min")\n'),
            ('executor.py',
             '        if key is not None:\n            self.locks.hold_until(key, owner, finish)\n',
             '        claim.keep_until(finish)\n'),
            ('locks.py',
             '``hold_until`` (the time the run finished). A lease is active up to and including its end\ntime; an inactive lease no longer blocks anyone.\n',
             '``hold_until`` (the time the run finished). A lease is active before its end time and not\nat it: a lease that ends at ``t`` frees its key for another run at ``t``. A lease without an\nend stays active. An inactive lease no longer blocks anyone.\n'),
            ('locks.py',
             '        return self.expires is None or now <= self.expires\n',
             '        if self.expires is None:\n            return True\n        return self.expires > now\n'),
        ],
    },
    {
        "name": 'partial-independent-invalid-minutes-keep-lock',
        "kind": 'partial',
        "intent": 'Partial (public-only session): exclusive lease end and release when the command raises, timeout/success holds as specified; but a command that returns invalid minutes is recorded failed while its lock stays open (never released), so later runs of the key stay blocked.',
        "edits": [
            ('executor.py',
             'simulated: a run starts at its scheduled time and finishes ``duration`` minutes later.\n"""\n',
             'simulated: a run starts at its scheduled time and finishes ``duration`` minutes later.\n\nA run that takes its concurrency lock always settles it: a success holds it until the run\nfinished, a timeout until the cut-off (start + ``timeout_minutes``), and a failure gives it\nback at once.\n"""\n'),
            ('executor.py',
             '    deferred_from: datetime | None = None\n\n',
             '    deferred_from: datetime | None = None\n\n\nclass _Claim:\n    """A taken concurrency lock that must be settled exactly once."""\n\n    def __init__(self, locks, key, owner):\n        self.locks, self.key, self.owner = locks, key, owner\n        self.settled = key is None\n\n    def keep_until(self, end: datetime) -> None:\n        if not self.settled:\n            self.locks.hold_until(self.key, self.owner, end)\n            self.settled = True\n\n    def give_back(self) -> None:\n        if not self.settled:\n            self.locks.release(self.key, self.owner)\n            self.settled = True\n\n'),
            ('executor.py',
             '            return self._record(job, request, BLOCKED, None, None, f"{key} held by {holder}")\n        context = RunContext(job.name, at, request.deferred_from)\n',
             '            return self._record(job, request, BLOCKED, None, None, f"{key} held by {holder}")\n        claim = _Claim(self.locks, key, owner)\n        context = RunContext(job.name, at, request.deferred_from)\n'),
            ('executor.py',
             '            minutes = _duration(command(context))\n',
             '            returned = command(context)\n'),
            ('executor.py',
             '        except Exception as exc:\n            return self._record(job, request, FAILED, at, at, f"{type(exc).__name__}: {exc}")\n',
             '        except Exception as exc:\n            claim.give_back()\n            return self._record(job, request, FAILED, at, at, f"{type(exc).__name__}: {exc}")\n        try:\n            minutes = _duration(returned)\n        except ValueError as exc:\n            return self._record(job, request, FAILED, at, at, f"{type(exc).__name__}: {exc}")\n'),
            ('executor.py',
             '            end = add_minutes(at, job.timeout_minutes)\n            return self._record(job, request, TIMEOUT, at, end, f"stopped after {job.timeout_minutes} min")\n',
             '            end = add_minutes(at, job.timeout_minutes)\n            claim.keep_until(end)\n            return self._record(job, request, TIMEOUT, at, end, f"stopped after {job.timeout_minutes} min")\n'),
            ('executor.py',
             '        if key is not None:\n            self.locks.hold_until(key, owner, finish)\n',
             '        claim.keep_until(finish)\n'),
            ('locks.py',
             '``hold_until`` (the time the run finished). A lease is active up to and including its end\ntime; an inactive lease no longer blocks anyone.\n',
             '``hold_until`` (the time the run finished). A lease is active before its end time and not\nat it: a lease that ends at ``t`` frees its key for another run at ``t``. A lease without an\nend stays active. An inactive lease no longer blocks anyone.\n'),
            ('locks.py',
             '        return self.expires is None or now <= self.expires\n',
             '        if self.expires is None:\n            return True\n        return self.expires > now\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
