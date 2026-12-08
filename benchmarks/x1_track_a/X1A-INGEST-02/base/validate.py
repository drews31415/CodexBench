"""Row validation: turn a parsed row into a typed record, or report what is wrong.

For each schema field in schema order: an empty (after trimming) or missing cell uses the
field default, unless the field is required (issue ``required value missing``). Otherwise
the trimmed text is parsed for the field kind; a field with ``choices`` must hold one of
them. The first problem found ends the validation of the row.
"""

from dataclasses import dataclass

from fields import parse_value
from ingest_errors import FieldError

MISSING = "required value missing"


@dataclass(frozen=True)
class Issue:
    line: int
    column: str | None
    message: str

    def text(self) -> str:
        where = f"line {self.line}" + (f", {self.column}" if self.column else "")
        return f"{where}: {self.message}"


def cell(row, mapping: dict, name: str) -> str:
    """The trimmed cell for field ``name``; empty when the column is absent or the row is short."""
    index = mapping.get(name)
    if index is None or index >= len(row.fields):
        return ""
    return row.fields[index].strip()


def check_value(field, text: str):
    """Parse one non-empty cell for ``field``; raise ``FieldError``."""
    value = parse_value(field.kind, text)
    if field.choices and value not in field.choices:
        raise FieldError("not one of " + ", ".join(str(c) for c in field.choices))
    return value


def validate_row(schema, mapping: dict, row) -> tuple[dict | None, list[Issue]]:
    """``(record, [])`` for a valid row, ``(None, issues)`` otherwise."""
    record: dict = {}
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


def row_width_issue(row, header) -> Issue | None:
    """An issue when a row has more cells than the header (extra cells are never read)."""
    if header is not None and len(row.fields) > len(header.fields):
        return Issue(row.line_no, None, f"{len(row.fields)} cells but the header has {len(header.fields)}")
    return None
