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
