"""Run report.

Counters: ``total_rows`` (data rows read), ``accepted`` (written to the sink), ``invalid``,
``duplicates`` and ``rejected`` (refused by the sink). ``issues`` lists validation and sink
problems; ``duplicate_lines`` lists ``(line, first_line)`` pairs.
"""

from dataclasses import dataclass, field

from textutil import truncate


@dataclass
class Report:
    total_rows: int = 0
    accepted: int = 0
    invalid: int = 0
    duplicates: int = 0
    rejected: int = 0
    issues: list = field(default_factory=list)
    duplicate_lines: list = field(default_factory=list)

    def add_invalid(self, issues) -> None:
        self.invalid += len(issues)
        self.issues.extend(issues)

    def add_duplicate(self, line: int, first_line: int) -> None:
        self.duplicates += 1
        self.duplicate_lines.append((line, first_line))

    def add_rejected(self, issue) -> None:
        self.rejected += 1
        self.issues.append(issue)

    def sorted_issues(self) -> list:
        return sorted(self.issues, key=lambda issue: (issue.line, issue.column or ""))

    def consistent(self) -> bool:
        return self.accepted + self.invalid + self.duplicates + self.rejected == self.total_rows

    def summary(self) -> dict:
        return {"total_rows": self.total_rows, "accepted": self.accepted, "invalid": self.invalid,
                "duplicates": self.duplicates, "rejected": self.rejected, "issues": len(self.issues)}

    def to_text(self, width: int = 80) -> str:
        lines = [", ".join(f"{k}={v}" for k, v in self.summary().items())]
        lines.extend(truncate(issue.text(), width) for issue in self.sorted_issues())
        lines.extend(f"line {line}: duplicate of line {first}" for line, first in self.duplicate_lines)
        return "\n".join(lines)

    def by_column(self) -> dict:
        """Number of issues per column (``None`` for row-level issues), sorted by column name."""
        counts: dict = {}
        for issue in self.issues:
            counts[issue.column] = counts.get(issue.column, 0) + 1
        return dict(sorted(counts.items(), key=lambda item: (item[0] is None, item[0] or "")))
