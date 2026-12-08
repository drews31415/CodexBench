"""X1A-INGEST-03 variants, written from the public task package (task.json, base, public checks)."""

_VALIDATE = '''    record: dict = {}
    for field in schema.fields:
        text = cell(row, mapping, field.name)
        if text == "":
            if field.required:
                return None, [Issue(row.line_no, field.name, MISSING)]
            record[field.name] = field.default
            continue
        try:
            record[field.name] = check_value(field, text)
        except FieldError as exc:
            return None, [Issue(row.line_no, field.name, str(exc))]
    return record, []
'''
_VALIDATE_ALL = '''    record: dict = {}
    issues: list[Issue] = []
    for field in schema.fields:
        text = cell(row, mapping, field.name)
        if text == "":
            if field.required:
                issues.append(Issue(row.line_no, field.name, MISSING))
            else:
                record[field.name] = field.default
            continue
        try:
            record[field.name] = check_value(field, text)
        except FieldError as exc:
            issues.append(Issue(row.line_no, field.name, str(exc)))
    if issues:
        return None, issues
    return record, []
'''
_ADD_INVALID = '''    def add_invalid(self, issues) -> None:
        self.invalid += len(issues)
        self.issues.extend(issues)
'''
_SORTED = '''    def sorted_issues(self) -> list:
        return sorted(self.issues, key=lambda issue: (issue.line, issue.column or ""))
'''
_FIELDS = '''    duplicate_lines: list = field(default_factory=list)
'''
_RUN = '''        report = Report()
        header, rows = split_header'''

VARIANTS = [
    {
        "name": "alt-rank-key",
        "kind": "alternative",
        "intent": "Collect every issue; one invalid row per add_invalid call; a three-part rank orders the columns.",
        "edits": [
            ("validate.py", _VALIDATE, _VALIDATE_ALL),
            ("report.py", _FIELDS, _FIELDS + "    columns: tuple = ()\n"),
            ("report.py", _ADD_INVALID, '''    def add_invalid(self, issues) -> None:
        self.invalid += 1
        self.issues.extend(issues)
'''),
            ("report.py", _SORTED, '''    def sorted_issues(self) -> list:
        order = {name: index for index, name in enumerate(self.columns)}

        def rank(issue):
            if issue.column is None:
                return (issue.line, 0, 0, "")
            if issue.column in order:
                return (issue.line, 1, order[issue.column], "")
            return (issue.line, 2, 0, issue.column)

        return sorted(self.issues, key=rank)
'''),
            ("pipeline.py", _RUN, '''        report = Report(columns=tuple(self.schema.names))
        header, rows = split_header'''),
        ],
    },
    {
        "name": "alt-field-helper",
        "kind": "alternative",
        "intent": "A per-field helper returns (value, issue); the report keeps a column order list given after construction.",
        "edits": [
            ("validate.py", _VALIDATE, '''    record: dict = {}
    issues = []
    for field in schema.fields:
        value, issue = _check_field(field, cell(row, mapping, field.name), row.line_no)
        if issue is None:
            record[field.name] = value
        else:
            issues.append(issue)
    return (None, issues) if issues else (record, [])


def _check_field(field, text: str, line: int):
    if text == "":
        if field.required:
            return None, Issue(line, field.name, MISSING)
        return field.default, None
    try:
        return check_value(field, text), None
    except FieldError as exc:
        return None, Issue(line, field.name, str(exc))
'''),
            ("report.py", _FIELDS, _FIELDS + "    columns: tuple = field(default=())\n"),
            ("report.py", _ADD_INVALID, '''    def add_invalid(self, issues) -> None:
        issues = list(issues)
        if issues:
            self.invalid += 1
        self.issues.extend(issues)
'''),
            ("report.py", _SORTED, '''    def sorted_issues(self) -> list:
        listed = list(self.columns)
        late = len(listed)

        def key(issue):
            column = issue.column
            if column is None:
                return issue.line, -1, ""
            return issue.line, listed.index(column) if column in listed else late, column

        return sorted(self.issues, key=key)
'''),
            ("pipeline.py", _RUN, '''        report = Report()
        report.columns = tuple(self.schema.names)
        header, rows = split_header'''),
        ],
    },
    {
        "name": "partial-validate-only",
        "kind": "partial",
        "intent": "Collects every issue but still counts invalid per issue. Violates: invalid is a number of rows.",
        "edits": [("validate.py", _VALIDATE, _VALIDATE_ALL)],
    },
    {
        "name": "partial-alphabetical",
        "kind": "partial",
        "intent": "Collects issues and counts rows but never orders by schema. Violates: issues in schema column order.",
        "edits": [
            ("validate.py", _VALIDATE, _VALIDATE_ALL),
            ("report.py", _FIELDS, _FIELDS + "    columns: tuple = ()\n"),
            ("report.py", _ADD_INVALID, _ADD_INVALID.replace("len(issues)", "1")),
        ],
    },
    {
        "name": "partial-unlisted-first",
        "kind": "partial",
        "intent": "Orders listed columns but puts columns missing from the list before them, unsorted. Violates: unlisted columns go last by name.",
        "edits": [
            ("validate.py", _VALIDATE, _VALIDATE_ALL),
            ("report.py", _FIELDS, _FIELDS + "    columns: tuple = ()\n"),
            ("report.py", _ADD_INVALID, _ADD_INVALID.replace("len(issues)", "1")),
            ("report.py", _SORTED, '''    def sorted_issues(self) -> list:
        if not self.columns:
            return sorted(self.issues, key=lambda issue: (issue.line, issue.column or ""))
        order = list(self.columns)
        return sorted(self.issues, key=lambda i: (i.line, i.column is not None,
                                                  order.index(i.column) if i.column in order else -1))
'''),
            ("pipeline.py", _RUN, '''        report = Report(columns=tuple(self.schema.names))
        header, rows = split_header'''),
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
        "name": 'alt-independent-field-checker',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): validate_row runs a per-field checker returning (value, issue) over every field and collects all issues in schema order; Report gains columns (default ()) and add_invalid counts one row per call; sorted_issues uses a (line, group, position, name) key; the pipeline passes the schema field names as columns.',
        "edits": [
            ('pipeline.py',
             '        report = Report()\n',
             '        report = Report(columns=tuple(self.schema.names))\n'),
            ('report.py',
             'Counters: ``total_rows`` (data rows read), ``accepted`` (written to the sink), ``invalid``,\n``duplicates`` and ``rejected`` (refused by the sink). ``issues`` lists validation and sink\n',
             'Counters: ``total_rows`` (data rows read), ``accepted`` (written to the sink), ``invalid``\n(rows, however many issues each has), ``duplicates`` and ``rejected`` (refused by the sink). ``issues`` lists validation and sink\n'),
            ('report.py',
             '    duplicate_lines: list = field(default_factory=list)\n\n',
             '    duplicate_lines: list = field(default_factory=list)\n    columns: tuple = ()\n\n'),
            ('report.py',
             '        self.invalid += len(issues)\n',
             '        """One invalid row with all of its ``issues``."""\n        issues = list(issues)\n        if issues:\n            self.invalid += 1\n'),
            ('report.py',
             '        self.issues.extend(issues)\n\n',
             '        self.issues.extend(issues)\n\n    def _order(self):\n        """Sort key: line; then row-level issues, listed columns in ``columns`` order, and the\n        other columns by name."""\n        rank = {name: index for index, name in enumerate(self.columns)}\n\n        def key(issue):\n            if issue.column is None:\n                return (issue.line, 0, 0, "")\n            if issue.column in rank:\n                return (issue.line, 1, rank[issue.column], "")\n            return (issue.line, 2, 0, issue.column)\n        return key\n\n'),
            ('report.py',
             '        return sorted(self.issues, key=lambda issue: (issue.line, issue.column or ""))\n',
             '        return sorted(self.issues, key=self._order())\n'),
            ('validate.py',
             'them. The first problem found ends the validation of the row.\n',
             'them. Every field is checked, so a row reports all of its problems at once (at most one per\nfield, in schema order).\n'),
            ('validate.py',
             '\ndef validate_row(schema, mapping: dict, row) -> tuple[dict | None, list[Issue]]:\n',
             '\ndef _check_field(field, text: str, line: int) -> tuple[object, Issue | None]:\n    """``(value, None)`` for a usable cell, ``(None, issue)`` otherwise."""\n    if text == "":\n        if field.required:\n            return None, Issue(line, field.name, MISSING)\n        return field.default, None\n    try:\n        return check_value(field, text), None\n    except FieldError as exc:\n        return None, Issue(line, field.name, str(exc))\n\n\ndef validate_row(schema, mapping: dict, row) -> tuple[dict | None, list[Issue]]:\n'),
            ('validate.py',
             '    """``(record, [])`` for a valid row, ``(None, issues)`` otherwise."""\n',
             '    """``(record, [])`` for a valid row, ``(None, issues)`` with every problem otherwise."""\n'),
            ('validate.py',
             '    record: dict = {}\n    for field in schema.fields:\n',
             '    record: dict = {}\n    issues: list[Issue] = []\n    for field in schema.fields:\n'),
            ('validate.py',
             '        text = cell(row, mapping, field.name)\n        if text == "":\n            if field.required:\n                return None, [Issue(row.line_no, field.name, MISSING)]\n            record[field.name] = field.default\n            continue\n        try:\n            record[field.name] = check_value(field, text)\n        except FieldError as exc:\n            return None, [Issue(row.line_no, field.name, str(exc))]\n    return record, []\n',
             '        value, issue = _check_field(field, cell(row, mapping, field.name), row.line_no)\n        if issue is not None:\n            issues.append(issue)\n        else:\n            record[field.name] = value\n    return (None, issues) if issues else (record, [])\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
