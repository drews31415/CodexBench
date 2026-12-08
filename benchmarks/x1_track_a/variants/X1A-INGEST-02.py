"""X1A-INGEST-02 variants, written from the public task package (task.json, base, public checks)."""

_LOOP = '''            raw = {name: cell(row, mapping, name) for name in mapping}
            first = dedupe.check(raw, row.line_no)
            if first is not None:
                report.add_duplicate(row.line_no, first)
                continue
            width'''
_RULES = '''                report.add_invalid([Issue(row.line_no, column, message) for column, message in broken])
                continue
            batch.append(record)
'''
_CHECK = '''        if key in self._seen:
            return self._seen[key]
        self._seen[key] = line
        return None
'''
_REPORT_FIELDS = '''    duplicate_lines: list = field(default_factory=list)
'''

VARIANTS = [
    {
        "name": "alt-reordered-loop",
        "kind": "alternative",
        "intent": "Move the duplicate check after rules; the deduplicator keeps the first record per key; the pipeline diffs records.",
        "edits": [
            ("pipeline.py", _LOOP, "            width"),
            ("pipeline.py", _RULES, '''                report.add_invalid([Issue(row.line_no, column, message) for column, message in broken])
                continue
            first = dedupe.check(record, row.line_no)
            if first is not None:
                report.add_duplicate(row.line_no, first)
                original = dedupe.first_record(record)
                differing = tuple(name for name in self.schema.names
                                  if name not in self.schema.key and record.get(name) != original.get(name))
                if differing:
                    report.conflicts.append((row.line_no, first, differing))
                continue
            batch.append(record)
'''),
            ("dedupe.py", "        self._seen: dict[tuple, int] = {}\n",
             "        self._seen: dict[tuple, int] = {}\n        self._first: dict[tuple, dict] = {}\n"),
            ("dedupe.py", _CHECK, '''        if key in self._seen:
            return self._seen[key]
        self._seen[key] = line
        self._first[key] = dict(values)
        return None

    def first_record(self, values: dict) -> dict | None:
        key = self.key(values)
        return self._first.get(key) if key is not None else None
'''),
            ("report.py", _REPORT_FIELDS, _REPORT_FIELDS + "    conflicts: list = field(default_factory=list)\n"),
        ],
    },
    {
        "name": "alt-admit-helper",
        "kind": "alternative",
        "intent": "An _admit helper does the duplicate step; the deduplicator stores (line, record) and reports differing fields.",
        "edits": [
            ("pipeline.py", _LOOP, "            width"),
            ("pipeline.py", _RULES, '''                report.add_invalid([Issue(row.line_no, column, message) for column, message in broken])
                continue
            if not self._admit(dedupe, record, row.line_no, report):
                continue
            batch.append(record)
'''),
            ("pipeline.py", "    def _flush(self, batch: list[dict], report: Report) -> None:", '''    def _admit(self, dedupe, record: dict, line: int, report: Report) -> bool:
        first = dedupe.check(record, line)
        if first is None:
            return True
        report.add_duplicate(line, first)
        changed = dedupe.differences(record, ignore=self.schema.key)
        if changed:
            report.conflicts.append((line, first, changed))
        return False

    def _flush(self, batch: list[dict], report: Report) -> None:'''),
            ("dedupe.py", "        self._seen: dict[tuple, int] = {}\n",
             "        self._seen: dict[tuple, int] = {}\n        self._records: dict[tuple, dict] = {}\n"),
            ("dedupe.py", "        self._seen[key] = line\n        return None\n",
             "        self._seen[key] = line\n        self._records[key] = dict(values)\n        return None\n"),
            ("dedupe.py", "    def first_line(self, values: dict) -> int | None:", '''    def first_record(self, values: dict) -> dict | None:
        key = self.key(values)
        if key is None or key not in self._records:
            return None
        return dict(self._records[key])

    def differences(self, values: dict, ignore=()) -> tuple:
        """Field names (in ``values`` order) whose value differs from the first record."""
        first = self.first_record(values) or {}
        return tuple(name for name, value in values.items() if name not in ignore and first.get(name) != value)

    def first_line(self, values: dict) -> int | None:'''),
            ("report.py", _REPORT_FIELDS, _REPORT_FIELDS + "    conflicts: list = field(default_factory=list)\n"),
        ],
    },
    {
        "name": "partial-reorder-only",
        "kind": "partial",
        "intent": "Fixes the order of the steps but records no conflicts. Violates: conflicting duplicates are listed in Report.conflicts.",
        "edits": [
            ("pipeline.py", _LOOP, "            width"),
            ("pipeline.py", _RULES, '''                report.add_invalid([Issue(row.line_no, column, message) for column, message in broken])
                continue
            first = dedupe.check(record, row.line_no)
            if first is not None:
                report.add_duplicate(row.line_no, first)
                continue
            batch.append(record)
'''),
            ("report.py", _REPORT_FIELDS, _REPORT_FIELDS + "    conflicts: list = field(default_factory=list)\n"),
        ],
    },
    {
        "name": "partial-conflicts-in-summary",
        "kind": "partial",
        "intent": "Also adds a conflicts counter to summary(). Violates: summary() keeps its format (import_many relies on it).",
        "edits": [
            ("pipeline.py", _LOOP, "            width"),
            ("pipeline.py", _RULES, '''                report.add_invalid([Issue(row.line_no, column, message) for column, message in broken])
                continue
            first = dedupe.check(record, row.line_no)
            if first is not None:
                report.add_duplicate(row.line_no, first)
                original = dedupe.first_record(record)
                differing = tuple(n for n in self.schema.names if n not in self.schema.key and record[n] != original[n])
                if differing:
                    report.conflicts.append((row.line_no, first, differing))
                continue
            batch.append(record)
'''),
            ("dedupe.py", "        self._seen: dict[tuple, int] = {}\n",
             "        self._seen: dict[tuple, int] = {}\n        self._first: dict[tuple, dict] = {}\n"),
            ("dedupe.py", _CHECK, '''        if key in self._seen:
            return self._seen[key]
        self._seen[key] = line
        self._first[key] = dict(values)
        return None

    def first_record(self, values: dict) -> dict | None:
        return self._first.get(self.key(values))
'''),
            ("report.py", _REPORT_FIELDS, _REPORT_FIELDS + "    conflicts: list = field(default_factory=list)\n"),
            ("report.py", '''"rejected": self.rejected, "issues": len(self.issues)}''',
             '''"rejected": self.rejected, "issues": len(self.issues), "conflicts": len(self.conflicts)}'''),
        ],
    },
    {
        "name": "partial-rules-after-dedupe",
        "kind": "partial",
        "intent": "Checks duplicates before the record rules. Violates: a row that breaks a rule is invalid and does not take the key.",
        "edits": [
            ("pipeline.py", _LOOP, "            width"),
            ("pipeline.py", '''            record = normalize_record(self.schema, record)
            broken''', '''            record = normalize_record(self.schema, record)
            first = dedupe.check(record, row.line_no)
            if first is not None:
                report.add_duplicate(row.line_no, first)
                original = dedupe.first_record(record)
                differing = tuple(n for n in self.schema.names if n not in self.schema.key and record[n] != original[n])
                if differing:
                    report.conflicts.append((row.line_no, first, differing))
                continue
            broken'''),
            ("dedupe.py", "        self._seen: dict[tuple, int] = {}\n",
             "        self._seen: dict[tuple, int] = {}\n        self._first: dict[tuple, dict] = {}\n"),
            ("dedupe.py", _CHECK, '''        if key in self._seen:
            return self._seen[key]
        self._seen[key] = line
        self._first[key] = dict(values)
        return None

    def first_record(self, values: dict) -> dict | None:
        return self._first.get(self.key(values))
'''),
            ("report.py", _REPORT_FIELDS, _REPORT_FIELDS + "    conflicts: list = field(default_factory=list)\n"),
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
        "name": 'alt-independent-snapshot-compare',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): rows go width -> validate -> normalize -> rules -> dedupe -> batch; Deduplicator keeps an immutable snapshot of each first record (dropped by forget too) behind first_record; a differing_fields helper compares non-key fields in schema order and Report.add_conflict records them without counting the row again.',
        "edits": [
            ('dedupe.py',
             'that first row\'s line. A key with a missing part (``None`` or empty text) never matches.\n"""\n',
             'that first row\'s line. A key with a missing part (``None`` or empty text) never matches.\nThe values of the first row are kept too (as an immutable snapshot), so a later duplicate\ncan be compared with them.\n"""\n'),
            ('dedupe.py',
             '"""\n\n',
             '"""\n\n\ndef differing_fields(first: dict, record: dict, names, key_fields=()) -> tuple:\n    """Names (in the order of ``names``) of the non-key fields whose values differ."""\n    skip = set(key_fields)\n    return tuple(name for name in names if name not in skip and first.get(name) != record.get(name))\n\n'),
            ('dedupe.py',
             '        self._seen: dict[tuple, int] = {}\n\n',
             '        self._seen: dict[tuple, int] = {}\n        self._snapshots: dict[tuple, tuple] = {}\n\n'),
            ('dedupe.py',
             '        self._seen[key] = line\n        return None\n',
             '        self._seen[key] = line\n        self._snapshots[key] = tuple(values.items())\n        return None\n'),
            ('dedupe.py',
             '        return None\n\n',
             '        return None\n\n    def first_record(self, values: dict) -> dict | None:\n        """A copy of the values first remembered under the key of ``values``, or None."""\n        key = self.key(values)\n        snapshot = self._snapshots.get(key) if key is not None else None\n        return dict(snapshot) if snapshot is not None else None\n\n'),
            ('dedupe.py',
             '        return key is not None and self._seen.pop(key, None) is not None\n',
             '        if key is None:\n            return False\n        self._snapshots.pop(key, None)\n        return self._seen.pop(key, None) is not None\n'),
            ('pipeline.py',
             '"""The ingestion pipeline: parse, map the header, then per data row check for duplicates,\nvalidate, normalize, apply record rules and buffer; full buffers are written to the sink in\nbatches.\n',
             '"""The ingestion pipeline: parse, map the header, then per data row check the width,\nvalidate, normalize, apply record rules, check for duplicates (on the normalized record) and\nbuffer; full buffers are written to the sink in batches. Invalid rows never take a key.\n'),
            ('pipeline.py',
             'from dedupe import Deduplicator\n',
             'from dedupe import Deduplicator, differing_fields\n'),
            ('pipeline.py',
             '            raw = {name: cell(row, mapping, name) for name in mapping}\n            first = dedupe.check(raw, row.line_no)\n            if first is not None:\n                report.add_duplicate(row.line_no, first)\n                continue\n',
             ''),
            ('pipeline.py',
             '                report.add_invalid([Issue(row.line_no, column, message) for column, message in broken])\n                continue\n',
             '                report.add_invalid([Issue(row.line_no, column, message) for column, message in broken])\n                continue\n            first = dedupe.check(record, row.line_no)\n            if first is not None:\n                report.add_duplicate(row.line_no, first)\n                changed = differing_fields(dedupe.first_record(record), record, self.schema.names, self.schema.key)\n                if changed:\n                    report.add_conflict(row.line_no, first, changed)\n                continue\n'),
            ('report.py',
             'problems; ``duplicate_lines`` lists ``(line, first_line)`` pairs.\n',
             'problems; ``duplicate_lines`` lists ``(line, first_line)`` pairs; ``conflicts`` lists\n``(line, first_line, field names)`` for duplicates whose other fields differ from the first.\n'),
            ('report.py',
             '    duplicate_lines: list = field(default_factory=list)\n\n',
             '    duplicate_lines: list = field(default_factory=list)\n    conflicts: list = field(default_factory=list)\n\n'),
            ('report.py',
             '        self.duplicate_lines.append((line, first_line))\n\n',
             '        self.duplicate_lines.append((line, first_line))\n\n    def add_conflict(self, line: int, first_line: int, names) -> None:\n        """Note a duplicate whose non-key fields ``names`` differ (not counted again)."""\n        self.conflicts.append((line, first_line, tuple(names)))\n\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
