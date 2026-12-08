"""Normalizers applied to valid records, per field, in the order the schema lists them.

Normalizers only change ``str`` values; other values (numbers, dates, None) pass through.
"""

from textutil import normalize_space


def _digits(text: str) -> str:
    return "".join(ch for ch in text if ch.isdigit())


NORMALIZERS = {
    "trim": str.strip,
    "lower": str.lower,
    "upper": str.upper,
    "title": str.title,
    "collapse": normalize_space,
    "digits": _digits,
}


def normalize_value(names, value):
    if not isinstance(value, str):
        return value
    for name in names:
        try:
            value = NORMALIZERS[name](value)
        except KeyError:
            raise ValueError(f"unknown normalizer: {name}") from None
    return value


def normalize_record(schema, record: dict) -> dict:
    """A new record with every field's normalizers applied."""
    return {field.name: normalize_value(field.normalizers, record.get(field.name)) for field in schema.fields}
