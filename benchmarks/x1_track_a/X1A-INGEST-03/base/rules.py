"""Record rules checked after a row has been validated and normalized.

A rule is a small object with ``name``, ``column`` and ``check(record) -> message or None``.
Rules see normalized values. Built-in rules: ``between`` (numeric range, inclusive),
``matches`` (regular expression on text, full match), ``one_of_when`` (a field limited to some
values when another field has a given value).

Cross-record checks (run on the records a sink received) return the sorted 0-based indexes
of failing records: ``unique``, ``required_if``, ``references``; ``run_all`` runs several.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    name: str
    column: str
    check: object

    def message(self, record: dict) -> str | None:
        return self.check(record)


def between(column: str, low, high) -> Rule:
    def check(record):
        value = record.get(column)
        if value is None:
            return None
        if not low <= value <= high:
            return f"must be between {low} and {high}"
        return None
    return Rule(f"{column}-between", column, check)


def matches(column: str, pattern: str, description: str) -> Rule:
    compiled = re.compile(pattern)

    def check(record):
        value = record.get(column)
        if value is None or value == "":
            return None
        return None if compiled.fullmatch(value) else f"is not {description}"
    return Rule(f"{column}-matches", column, check)


def one_of_when(column: str, allowed, when_column: str, when_value) -> Rule:
    allowed = tuple(allowed)

    def check(record):
        if record.get(when_column) != when_value or record.get(column) is None:
            return None
        return None if record.get(column) in allowed else f"must be one of {', '.join(map(str, allowed))}"
    return Rule(f"{column}-when-{when_column}", column, check)


def apply_rules(rules, record: dict) -> list[tuple[str, str]]:
    """``(column, message)`` for every failing rule, in rule order."""
    failures = []
    for rule in rules:
        message = rule.message(record)
        if message is not None:
            failures.append((rule.column, message))
    return failures


EMAIL = matches("email", r"[^@\s]+@[^@\s]+\.[^@\s]+", "an e-mail address")
ADULT_AGE = between("age", 0, 150)


# -- cross-record checks ------------------------------------------------------------
def unique(records, field: str) -> list[int]:
    seen: dict = {}
    failing = []
    for index, record in enumerate(records):
        value = record.get(field)
        if value is None or value == "":
            continue
        if value in seen:
            failing.append(index)
        else:
            seen[value] = index
    return failing


def required_if(records, field: str, when_field: str, when_value) -> list[int]:
    return [index for index, record in enumerate(records)
            if record.get(when_field) == when_value and record.get(field) in (None, "")]


def references(records, field: str, known) -> list[int]:
    allowed = set(known)
    return [index for index, record in enumerate(records)
            if record.get(field) not in (None, "") and record.get(field) not in allowed]


def run_all(records, rules) -> dict[str, list[int]]:
    """``rules``: ``{name: (check, args...)}``. Returns ``{name: failing indexes}`` for failing rules."""
    result = {}
    for name in sorted(rules):
        check, *args = rules[name]
        failing = check(records, *args)
        if failing:
            result[name] = failing
    return result
