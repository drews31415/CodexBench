"""Differences between two configuration trees, leaf by leaf."""

from dataclasses import dataclass

from paths import flatten
from redact import MASK


@dataclass(frozen=True)
class Change:
    path: str
    kind: str
    old: object = None
    new: object = None

    def line(self) -> str:
        if self.kind == "added":
            return f"+ {self.path} = {self.new!r}"
        if self.kind == "removed":
            return f"- {self.path} = {self.old!r}"
        return f"~ {self.path}: {self.old!r} -> {self.new!r}"


def diff(old, new, secrets=()) -> list[Change]:
    """Changes from ``old`` to ``new``, sorted by path. Values of paths in ``secrets`` are
    shown as ``MASK``."""
    before, after = flatten(old), flatten(new)
    hidden = set(secrets)
    changes = []
    for path in sorted(set(before) | set(after)):
        if path not in after:
            changes.append(Change(path, "removed", before[path]))
        elif path not in before:
            changes.append(Change(path, "added", None, after[path]))
        elif before[path] != after[path] or type(before[path]) is not type(after[path]):
            if path in hidden:
                changes.append(Change(path, "changed", MASK, MASK))
            else:
                changes.append(Change(path, "changed", before[path], after[path]))
    return changes


def to_lines(changes) -> list[str]:
    return [change.line() for change in changes]


def summary(changes) -> dict:
    """Number of changes per kind."""
    counts = {"added": 0, "removed": 0, "changed": 0}
    for change in changes:
        counts[change.kind] += 1
    return counts


def paths_changed(changes) -> list[str]:
    """The paths of the changes, in order."""
    return [change.path for change in changes]
