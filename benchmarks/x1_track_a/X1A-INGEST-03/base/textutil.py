"""Text helpers shared by the CSV parser, the normalizers and the report.

Physical lines are numbered from 1. ``\\r\\n`` and lone ``\\r`` count as line breaks.
Blank lines and comment lines (first non-space character ``#``) carry no data.
"""

BOM = "\ufeff"


def strip_bom(text: str) -> str:
    return text[1:] if text.startswith(BOM) else text


def normalize_space(text: str) -> str:
    """Collapse every run of whitespace to one space and trim both ends."""
    return " ".join(text.split())


def physical_lines(text: str) -> list[tuple[int, str]]:
    """``(line number, text)`` for every physical line; a final line break adds no empty line."""
    body = strip_bom(text).replace("\r\n", "\n").replace("\r", "\n")
    if not body:
        return []
    parts = body.split("\n")
    if body.endswith("\n"):
        parts.pop()
    return [(index, part) for index, part in enumerate(parts, start=1)]


def is_blank(line: str) -> bool:
    return not line.strip()


def is_comment(line: str) -> bool:
    return line.lstrip().startswith("#")


def logical_lines(text: str):
    """Yield ``(line number, text)`` for each line that carries data (not blank, not a comment)."""
    for number, line in physical_lines(text):
        if is_blank(line) or is_comment(line):
            continue
        yield number, line


def count_data_lines(text: str) -> int:
    """How many data lines ``logical_lines`` yields (the header line included)."""
    return sum(1 for _ in logical_lines(text))


def truncate(text: str, width: int) -> str:
    """Shorten to ``width`` characters, marking the cut with ``...``."""
    if width < 4:
        raise ValueError("width must be at least 4")
    return text if len(text) <= width else text[: width - 3] + "..."


def one_line(text: str) -> str:
    """Show a value on one line: line breaks become the two characters ``\\n``."""
    return text.replace("\r\n", "\n").replace("\n", "\\n")
