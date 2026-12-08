"""Duplicate detection by key fields.

The first row with a given key is kept; later rows with the same key are duplicates of
that first row's line. A key with a missing part (``None`` or empty text) never matches.
"""


class Deduplicator:
    def __init__(self, key_fields):
        self.key_fields = tuple(key_fields)
        self._seen: dict[tuple, int] = {}

    def key(self, values: dict) -> tuple | None:
        if not self.key_fields:
            return None
        parts = tuple(values.get(name) for name in self.key_fields)
        if any(part is None or part == "" for part in parts):
            return None
        return parts

    def check(self, values: dict, line: int) -> int | None:
        """Line of the first row with the same key, or None (and remember this row)."""
        key = self.key(values)
        if key is None:
            return None
        if key in self._seen:
            return self._seen[key]
        self._seen[key] = line
        return None

    def first_line(self, values: dict) -> int | None:
        key = self.key(values)
        return self._seen.get(key) if key is not None else None

    def __len__(self) -> int:
        return len(self._seen)

    def keys(self) -> list[tuple[tuple, int]]:
        """Every remembered key with the line that first used it, in line order."""
        return sorted(self._seen.items(), key=lambda item: item[1])

    def forget(self, values: dict) -> bool:
        """Drop a remembered key (for example after the first row was rolled back)."""
        key = self.key(values)
        return key is not None and self._seen.pop(key, None) is not None
