"""Concurrency locks with leases.

Runs of jobs that share a ``concurrency_key`` must not overlap. A run takes a lease on the
key; the lease has no end while the run is in progress and is then given an end time with
``hold_until`` (the time the run finished). A lease is active up to and including its end
time; an inactive lease no longer blocks anyone.
"""

from dataclasses import dataclass
from datetime import datetime

from sched_errors import LockError
from timeutil import format_time


@dataclass
class Lease:
    key: str
    owner: str
    acquired: datetime
    expires: datetime | None = None

    def active(self, now: datetime) -> bool:
        return self.expires is None or now <= self.expires

    def text(self) -> str:
        until = format_time(self.expires) if self.expires is not None else "open"
        return f"{self.key}: {self.owner} since {format_time(self.acquired)} until {until}"


class LockTable:
    def __init__(self):
        self._leases: dict[str, Lease] = {}

    def acquire(self, key: str, owner: str, now: datetime) -> bool:
        """Take ``key`` for ``owner``; ``False`` when another owner holds an active lease."""
        lease = self._leases.get(key)
        if lease is not None and lease.owner != owner and lease.active(now):
            return False
        self._leases[key] = Lease(key, owner, now)
        return True

    def hold_until(self, key: str, owner: str, until: datetime) -> Lease:
        """Give ``owner``'s lease on ``key`` an end time."""
        lease = self._leases.get(key)
        if lease is None or lease.owner != owner:
            raise LockError(f"{owner} does not hold {key}")
        lease.expires = until
        return lease

    def release(self, key: str, owner: str) -> bool:
        """Drop ``owner``'s lease at once; ``False`` when ``owner`` does not hold ``key``."""
        lease = self._leases.get(key)
        if lease is None or lease.owner != owner:
            return False
        del self._leases[key]
        return True

    def holder(self, key: str, now: datetime) -> str | None:
        lease = self._leases.get(key)
        return lease.owner if lease is not None and lease.active(now) else None

    def lease(self, key: str) -> Lease | None:
        return self._leases.get(key)

    def held(self, now: datetime) -> list[str]:
        """Keys with an active lease, sorted."""
        return sorted(key for key, lease in self._leases.items() if lease.active(now))

    def expire(self, now: datetime) -> list[str]:
        """Forget inactive leases; return their keys, sorted."""
        gone = sorted(key for key, lease in self._leases.items() if not lease.active(now))
        for key in gone:
            del self._leases[key]
        return gone

    def describe(self) -> list[str]:
        return [self._leases[key].text() for key in sorted(self._leases)]
