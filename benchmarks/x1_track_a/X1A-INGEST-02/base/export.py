"""Write records back to CSV text, following the same quoting rules the parser reads.

A value is quoted when it contains the delimiter, a quote, a line break, or starts or ends
with a space; quotes inside are doubled. ``None`` becomes an empty cell, booleans become
``true``/``false``, dates use ISO format and other values use ``str``.
"""

from datetime import date

from textutil import normalize_space


def format_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def quote_cell(text: str, delimiter: str = ",") -> str:
    needs = (delimiter in text or '"' in text or "\n" in text or "\r" in text
             or text != text.strip())
    if not needs:
        return text
    return '"' + text.replace('"', '""') + '"'


def to_csv(records, columns, delimiter: str = ",", header: bool = True) -> str:
    """CSV text with one line per record (``\\n`` line ends, final newline included)."""
    lines = []
    if header:
        lines.append(delimiter.join(quote_cell(normalize_space(str(c)), delimiter) for c in columns))
    for record in records:
        lines.append(delimiter.join(quote_cell(format_value(record.get(c)), delimiter) for c in columns))
    return "\n".join(lines) + "\n" if lines else ""


def schema_csv(schema, records, delimiter: str = ",") -> str:
    return to_csv(records, schema.names, delimiter)


def column_widths(records, columns) -> dict[str, int]:
    """Widest formatted value per column, header included."""
    widths = {c: len(str(c)) for c in columns}
    for record in records:
        for c in columns:
            widths[c] = max(widths[c], len(format_value(record.get(c)).replace("\n", "\n")))
    return widths


def to_table(records, columns) -> str:
    """Fixed-width text table for a terminal; line breaks inside values are shown as ``\n``."""
    widths = column_widths(records, columns)
    lines = [" ".join(str(c).ljust(widths[c]) for c in columns).rstrip()]
    for record in records:
        cells = (format_value(record.get(c)).replace("\n", "\n").ljust(widths[c]) for c in columns)
        lines.append(" ".join(cells).rstrip())
    return "\n".join(lines)
