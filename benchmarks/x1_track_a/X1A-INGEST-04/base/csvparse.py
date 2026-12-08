"""CSV parsing.

Rules: fields are separated by the delimiter; a field that starts with ``"`` is quoted and
may contain the delimiter; inside a quoted field ``""`` stands for one ``"``. After the
closing quote only the delimiter or the end of the row may follow. Spaces around unquoted
fields are kept (fields are trimmed later). Each row remembers the physical line it starts
on.
"""

from dataclasses import dataclass

from ingest_errors import ParseError
from textutil import logical_lines


@dataclass(frozen=True)
class Row:
    line_no: int
    fields: tuple


def parse_line(line: str, delimiter: str = ",", line_no: int = 0) -> list[str]:
    if len(delimiter) != 1 or delimiter == '"':
        raise ValueError("delimiter must be one character other than a quote")
    fields: list[str] = []
    current: list[str] = []
    in_quotes = False
    quoted = False
    i = 0
    while i < len(line):
        ch = line[i]
        if in_quotes:
            if ch == '"':
                if i + 1 < len(line) and line[i + 1] == '"':
                    current.append('"')
                    i += 2
                    continue
                in_quotes = False
                if i + 1 < len(line) and line[i + 1] != delimiter:
                    raise ParseError(line_no, "unexpected character after closing quote")
            else:
                current.append(ch)
        elif ch == delimiter:
            fields.append("".join(current))
            current, quoted = [], False
        elif ch == '"' and not current and not quoted:
            in_quotes = quoted = True
        else:
            current.append(ch)
        i += 1
    if in_quotes:
        raise ParseError(line_no, "unterminated quoted field")
    fields.append("".join(current))
    return fields


def parse_csv(text: str, delimiter: str = ",") -> list[Row]:
    """Every data row of ``text`` (header included), skipping blank and comment lines."""
    return [Row(number, tuple(parse_line(line, delimiter, number))) for number, line in logical_lines(text)]


def split_header(rows: list[Row]) -> tuple[Row | None, list[Row]]:
    if not rows:
        return None, []
    return rows[0], rows[1:]
