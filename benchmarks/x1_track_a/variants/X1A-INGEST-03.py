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
