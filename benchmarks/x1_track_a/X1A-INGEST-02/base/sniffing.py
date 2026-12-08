"""Look at unknown CSV text before writing a schema.

Guess the delimiter of CSV text.

Candidates are ``,``, ``;``, tab and ``|``. For each candidate the first ``sample`` data lines
are split with the CSV parser; the winner is the candidate that gives the same number of
cells (at least two) on the most lines. Ties go to the earlier candidate in that list. Lines
that do not parse with a candidate count against it.

Column profiling of raw parsed rows (before validation).

Used to look at an unknown file before writing a schema: for each header column, how many
cells are empty, how many distinct values there are, the shortest and longest value and the
narrowest field kind that every non-empty value parses as.
"""

from dataclasses import dataclass, field

from csvparse import parse_csv, parse_line, split_header
from fields import PARSERS
from ingest_errors import FieldError, ParseError
from textutil import logical_lines, normalize_space

CANDIDATES = (",", ";", "\t", "|")


def cell_counts(text: str, delimiter: str, sample: int = 20) -> list[int | None]:
    counts: list[int | None] = []
    for number, line in logical_lines(text):
        if len(counts) >= sample:
            break
        try:
            counts.append(len(parse_line(line, delimiter, number)))
        except ParseError:
            counts.append(None)
    return counts


def score(counts: list[int | None]) -> int:
    """Number of lines that share the most common cell count (of at least two cells)."""
    tally: dict[int, int] = {}
    for count in counts:
        if count is not None and count >= 2:
            tally[count] = tally.get(count, 0) + 1
    return max(tally.values(), default=0)


def sniff_delimiter(text: str, sample: int = 20, default: str = ",") -> str:
    best, best_score = default, 0
    for candidate in CANDIDATES:
        value = score(cell_counts(text, candidate, sample))
        if value > best_score:
            best, best_score = candidate, value
    return best


def looks_like_header(cells, schema) -> bool:
    """True when at least half of the schema's required fields appear among the cells."""
    wanted = [f for f in schema.fields if f.required]
    if not wanted:
        return False
    lowered = {c.strip().lower() for c in cells}
    hits = sum(1 for f in wanted if f.name.lower() in lowered or any(a.lower() in lowered for a in f.aliases))
    return hits * 2 >= len(wanted)


# -- column profiles ----------------------------------------------------------------

KIND_ORDER = ("bool", "int", "decimal", "date", "text")


@dataclass
class ColumnProfile:
    name: str
    cells: int = 0
    empty: int = 0
    values: dict = field(default_factory=dict)
    min_length: int | None = None
    max_length: int | None = None
    kinds: set = field(default_factory=lambda: set(KIND_ORDER))

    @property
    def distinct(self) -> int:
        return len(self.values)

    @property
    def kind(self) -> str:
        for kind in KIND_ORDER:
            if kind in self.kinds:
                return kind
        return "text"

    def most_common(self, n: int = 3) -> list[tuple[str, int]]:
        return sorted(self.values.items(), key=lambda item: (-item[1], item[0]))[:n]

    def add(self, text: str) -> None:
        self.cells += 1
        value = text.strip()
        if not value:
            self.empty += 1
            return
        self.values[value] = self.values.get(value, 0) + 1
        length = len(value)
        self.min_length = length if self.min_length is None else min(self.min_length, length)
        self.max_length = length if self.max_length is None else max(self.max_length, length)
        for kind in list(self.kinds):
            if kind == "text":
                continue
            try:
                PARSERS[kind](value)
            except FieldError:
                self.kinds.discard(kind)


def profile_rows(header, rows) -> list[ColumnProfile]:
    """One profile per header cell, in header order. Short rows count as empty cells."""
    profiles = [ColumnProfile(normalize_space(name) or f"column{index + 1}")
                for index, name in enumerate(header.fields)]
    for row in rows:
        for index, profile in enumerate(profiles):
            profile.add(row.fields[index] if index < len(row.fields) else "")
    return profiles


def suggest_fields(profiles) -> list[tuple[str, str, bool]]:
    """``(name, kind, required)`` suggestions: required when no cell was empty."""
    return [(p.name.lower(), p.kind, p.cells > 0 and p.empty == 0) for p in profiles]


def render(profiles) -> str:
    lines = ["column kind cells empty distinct"]
    for p in profiles:
        lines.append(f"{p.name} {p.kind} {p.cells} {p.empty} {p.distinct}")
    return "\n".join(lines)


def profile_text(text: str, delimiter: str | None = None) -> list[ColumnProfile]:
    """Profile CSV text; the delimiter is guessed when not given. Empty text gives no columns."""
    delimiter = delimiter or sniff_delimiter(text)
    header, rows = split_header(parse_csv(text, delimiter))
    return profile_rows(header, rows) if header is not None else []
