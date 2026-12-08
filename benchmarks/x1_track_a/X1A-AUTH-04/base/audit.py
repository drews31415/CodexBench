"""Append-only audit log.

Every event has a sequence number (starting at 1), a timestamp from the clock, an event
name, the username it concerns and a dictionary of details.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AuditEvent:
    seq: int
    at: int
    event: str
    username: str
    details: dict = field(default_factory=dict)


class AuditLog:
    def __init__(self, clock):
        self._clock = clock
        self._events: list[AuditEvent] = []

    def record(self, event: str, username: str, **details) -> int:
        if not isinstance(event, str) or not event:
            raise ValueError("event must be a non-empty string")
        seq = len(self._events) + 1
        self._events.append(AuditEvent(seq, self._clock.now(), event, username, dict(sorted(details.items()))))
        return seq

    def events(self) -> list[AuditEvent]:
        return list(self._events)

    def names(self) -> list[str]:
        """Event names in order, convenient for assertions."""
        return [e.event for e in self._events]

    def for_user(self, username: str) -> list[AuditEvent]:
        """Events about ``username``, in order."""
        return [e for e in self._events if e.username == username]

    def since(self, seq: int) -> list[AuditEvent]:
        """Events with a sequence number greater than ``seq``."""
        return [e for e in self._events if e.seq > seq]

    def count(self, event: str) -> int:
        return sum(1 for e in self._events if e.event == event)
