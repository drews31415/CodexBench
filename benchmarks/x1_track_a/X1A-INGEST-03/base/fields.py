"""Value parsers for field kinds: ``text``, ``int``, ``decimal``, ``bool``, ``date``.

Every parser receives text that is already trimmed and not empty, and raises
``FieldError`` with a short message when the text does not fit.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from ingest_errors import FieldError

_INT = re.compile(r"[+-]?[0-9]+")
_DECIMAL = re.compile(r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
TRUE_WORDS = frozenset({"true", "yes", "y", "1"})
FALSE_WORDS = frozenset({"false", "no", "n", "0"})


def parse_text(text: str) -> str:
    return text


def parse_int(text: str) -> int:
    if not _INT.fullmatch(text):
        raise FieldError("not an integer")
    return int(text)


def parse_decimal(text: str) -> Decimal:
    if not _DECIMAL.fullmatch(text):
        raise FieldError("not a decimal number")
    try:
        return Decimal(text)
    except InvalidOperation:
        raise FieldError("not a decimal number") from None


def parse_bool(text: str) -> bool:
    lowered = text.lower()
    if lowered in TRUE_WORDS:
        return True
    if lowered in FALSE_WORDS:
        return False
    raise FieldError("not a yes/no value")


def parse_date(text: str) -> date:
    if not _DATE.fullmatch(text):
        raise FieldError("not a date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise FieldError("not a valid calendar date") from None


PARSERS = {"text": parse_text, "int": parse_int, "decimal": parse_decimal, "bool": parse_bool, "date": parse_date}


def parse_value(kind: str, text: str):
    try:
        parser = PARSERS[kind]
    except KeyError:
        raise ValueError(f"unknown field kind: {kind}") from None
    return parser(text)
