"""X1A-INGEST-01 variants, written from the public task package (task.json, base, public checks)."""

_LOGICAL = '''def logical_lines(text: str):
    """Yield ``(line number, text)`` for each line that carries data (not blank, not a comment)."""
    for number, line in physical_lines(text):
        if is_blank(line) or is_comment(line):
            continue
        yield number, line
'''
_PARSE_CSV = '''    return [Row(number, tuple(parse_line(line, delimiter, number))) for number, line in logical_lines(text)]'''
_PARSE_CSV_NEW = '''    return [Row(number, tuple(parse_line(line, delimiter, number)))
            for number, line in logical_lines(text, delimiter)]'''

VARIANTS = [
    {
        "name": "alt-quote-state-per-line",
        "kind": "alternative",
        "intent": "Carry the open-quote state from line to line with a small scanner; join while open.",
        "edits": [
            ("textutil.py", _LOGICAL, '''def _still_open(line: str, delimiter: str, open_: bool) -> bool:
    """Quote state at the end of ``line`` given the state at its start."""
    at_field_start = not open_
    i = 0
    while i < len(line):
        ch = line[i]
        if open_:
            if ch == '"':
                if i + 1 < len(line) and line[i + 1] == '"':
                    i += 2
                    continue
                open_ = False
        elif ch == delimiter:
            at_field_start = True
            i += 1
            continue
        elif ch == '"' and at_field_start:
            open_ = True
        at_field_start = False
        i += 1
    return open_


def logical_lines(text: str, delimiter: str = ","):
    """Yield ``(start line, record text)``; a quoted field may run over several lines."""
    start, parts, open_ = None, [], False
    for number, line in physical_lines(text):
        if not open_:
            if is_blank(line) or is_comment(line):
                continue
            start, parts = number, []
        parts.append(line)
        open_ = _still_open(line, delimiter, open_)
        if not open_:
            yield start, "\\n".join(parts)
    if open_:
        yield start, "\\n".join(parts)
'''),
            ("csvparse.py", _PARSE_CSV, _PARSE_CSV_NEW),
        ],
    },
    {
        "name": "alt-character-stream",
        "kind": "alternative",
        "intent": "Walk the normalized text character by character, splitting records at newlines outside quotes.",
        "edits": [
            ("textutil.py", _LOGICAL, '''def logical_lines(text: str, delimiter: str = ","):
    """Yield ``(start line, record text)``; newlines inside quoted fields stay in the record."""
    body = strip_bom(text).replace("\\r\\n", "\\n").replace("\\r", "\\n")
    line_no, start, buf = 1, 1, []
    in_quotes, field_start = False, True
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "\\n" and not in_quotes:
            record = "".join(buf)
            if not (is_blank(record) or is_comment(record)):
                yield start, record
            buf, line_no, field_start = [], line_no + 1, True
            start = line_no
            i += 1
            continue
        if ch == "\\n":
            line_no += 1
        if in_quotes:
            if ch == '"' and body[i + 1:i + 2] == '"':
                buf.append('""')
                i += 2
                continue
            if ch == '"':
                in_quotes = False
        elif ch == '"' and field_start:
            in_quotes = True
        field_start = ch == delimiter and not in_quotes
        buf.append(ch)
        i += 1
    record = "".join(buf)
    if buf and not (is_blank(record) or is_comment(record)) or in_quotes:
        yield start, record
'''),
            ("csvparse.py", _PARSE_CSV, _PARSE_CSV_NEW),
        ],
    },
    {
        "name": "partial-parser-only",
        "kind": "partial",
        "intent": "Joins continuation lines inside parse_csv and leaves textutil alone. Violates: logical_lines itself yields multi-line records.",
        "edits": [
            ("csvparse.py", _PARSE_CSV, '''    rows, pending, start = [], None, None
    for number, line in physical_lines(text):
        if pending is None and (is_blank(line) or is_comment(line)):
            continue
        candidate = line if pending is None else pending + "\\n" + line
        start = number if pending is None else start
        try:
            rows.append(Row(start, tuple(parse_line(candidate, delimiter, start))))
            pending = None
        except ParseError as exc:
            if exc.message != "unterminated quoted field":
                raise
            pending = candidate
    if pending is not None:
        raise ParseError(start, "unterminated quoted field")
    return rows'''),
            ("csvparse.py", "from textutil import logical_lines\n", "from textutil import is_blank, is_comment, logical_lines, physical_lines\n"),
        ],
    },
    {
        "name": "partial-last-line-number",
        "kind": "partial",
        "intent": "Joins records correctly but numbers them by their last physical line. Violates: line_no is the start line.",
        "edits": [
            ("textutil.py", _LOGICAL, '''def logical_lines(text: str, delimiter: str = ","):
    parts, open_ = [], False
    for number, line in physical_lines(text):
        if not open_ and (is_blank(line) or is_comment(line)):
            continue
        parts.append(line)
        field_start = not open_
        for i, ch in enumerate(line):
            if open_:
                if ch == '"':
                    open_ = line[i + 1:i + 2] == '"' or (i > 0 and line[i - 1] == '"' and False)
            elif ch == '"' and field_start:
                open_ = True
            field_start = ch == delimiter and not open_
        if not open_:
            yield number, "\\n".join(parts)
            parts = []
    if parts:
        yield number, "\\n".join(parts)
'''),
            ("csvparse.py", _PARSE_CSV, _PARSE_CSV_NEW),
        ],
    },
    {
        "name": "partial-quote-parity",
        "kind": "partial",
        "intent": "Treats a record as open while it has an odd number of quote characters. Violates: a quote in the middle of an unquoted field is an ordinary character.",
        "edits": [
            ("textutil.py", _LOGICAL, '''def logical_lines(text: str, delimiter: str = ","):
    start, parts = None, []
    for number, line in physical_lines(text):
        if not parts:
            if is_blank(line) or is_comment(line):
                continue
            start = number
        parts.append(line)
        if "\\n".join(parts).count('"') % 2 == 0:
            yield start, "\\n".join(parts)
            parts = []
    if parts:
        yield start, "\\n".join(parts)
'''),
            ("csvparse.py", _PARSE_CSV, _PARSE_CSV_NEW),
        ],
    },
]
