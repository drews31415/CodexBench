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
