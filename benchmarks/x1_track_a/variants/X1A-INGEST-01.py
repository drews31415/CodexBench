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


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-body-scanner',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): logical_lines(text, delimiter=\',\') scans the whole normalized body once with a four-state machine (field start, unquoted, quoted, just closed - so "" re-opens), ending a record only at a line break outside quotes and skipping blank/comment lines only at record starts; parse_csv parses each record with the same delimiter and its start line.',
        "edits": [
            ('csvparse.py',
             'fields are kept (fields are trimmed later). Each row remembers the physical line it starts\non.\n',
             'fields are kept (fields are trimmed later). A quoted field may hold line breaks (as ``\\\\n``);\neach row remembers the physical line it starts on.\n'),
            ('csvparse.py',
             '    """Every data row of ``text`` (header included), skipping blank and comment lines."""\n    return [Row(number, tuple(parse_line(line, delimiter, number))) for number, line in logical_lines(text)]\n',
             '    """Every data row of ``text`` (header included), skipping blank and comment lines. A row\n    whose quoted field is still open at the end of the text is a ``ParseError`` at the line\n    where the row starts."""\n    return [Row(number, tuple(parse_line(record, delimiter, number)))\n            for number, record in logical_lines(text, delimiter)]\n'),
            ('textutil.py',
             'Blank lines and comment lines (first non-space character ``#``) carry no data.\n"""\n',
             'Blank lines and comment lines (first non-space character ``#``) carry no data.\n\nA record may span several physical lines when a quoted field holds a line break. Whether a\nquote is open follows the CSV rules of ``csvparse``: a ``"`` that is the first character of a\nfield opens a quoted field, ``""`` inside it is one quote, and a ``"`` in the middle of an\nunquoted field is an ordinary character.\n"""\n'),
            ('textutil.py',
             'BOM = "\\ufeff"\n\n',
             'BOM = "\\ufeff"\n\n# States of the record scanner.\n_FIELD_START, _UNQUOTED, _QUOTED, _CLOSED = range(4)\n\n'),
            ('textutil.py',
             'def logical_lines(text: str):\n    """Yield ``(line number, text)`` for each line that carries data (not blank, not a comment)."""\n    for number, line in physical_lines(text):\n        if is_blank(line) or is_comment(line):\n',
             'def _step(state: int, char: str, delimiter: str) -> int:\n    """The scanner state after ``char`` (never a line break)."""\n    if state == _QUOTED:\n        return _CLOSED if char == \'"\' else _QUOTED\n    if state == _CLOSED and char == \'"\':\n        return _QUOTED  # ``""``: an escaped quote, the field is still open\n    if char == delimiter:\n        return _FIELD_START\n    if state == _FIELD_START and char == \'"\':\n        return _QUOTED\n    return _UNQUOTED\n\n\ndef logical_lines(text: str, delimiter: str = ","):\n    """Yield ``(start line number, record text)`` for each record that carries data.\n\n    A line break inside an open quoted field joins the next physical line to the record (as\n    one ``\\\\n``); blank and comment lines are skipped only where a record would start.\n    """\n    body = strip_bom(text).replace("\\r\\n", "\\n").replace("\\r", "\\n")\n    size = len(body)\n    position, line_no = 0, 1\n    while position < size:\n        end = body.find("\\n", position)\n        first_line = body[position:size if end < 0 else end]\n        if is_blank(first_line) or is_comment(first_line):\n            position, line_no = (size if end < 0 else end + 1), line_no + 1\n'),
            ('textutil.py',
             '        yield number, line\n',
             '        start, start_line, state = position, line_no, _FIELD_START\n        index = position\n        while index < size:\n            char = body[index]\n            if char == "\\n":\n                if state != _QUOTED:\n                    break\n                line_no += 1\n            else:\n                state = _step(state, char, delimiter)\n            index += 1\n        yield start_line, body[start:index]\n        position, line_no = index + 1, line_no + 1\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
