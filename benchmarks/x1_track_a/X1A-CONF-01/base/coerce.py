"""Kinds of values and conversions from text.

``matches(kind, value)`` checks that a value already has a kind; ``coerce(kind, text)``
converts text (from the environment or a command line) to the kind. Kinds: ``str``,
``int``, ``float``, ``bool``, ``list`` (of strings) and ``any``.
"""

from conf_errors import CoercionError

TRUE_WORDS = ("true",)
FALSE_WORDS = ("false",)


def to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip()
    if text in TRUE_WORDS:
        return True
    if text in FALSE_WORDS:
        return False
    raise CoercionError(f"not a boolean: {value!r}")


def to_int(value) -> int:
    if isinstance(value, bool):
        raise CoercionError(f"not an integer: {value!r}")
    if isinstance(value, int):
        return value
    text = str(value).strip()
    digits = text[1:] if text[:1] in "+-" else text
    if not digits.isdigit():
        raise CoercionError(f"not an integer: {value!r}")
    return int(text)


def to_float(value) -> float:
    if isinstance(value, bool):
        raise CoercionError(f"not a number: {value!r}")
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except ValueError:
        raise CoercionError(f"not a number: {value!r}") from None


def to_str(value) -> str:
    if isinstance(value, (dict, list)):
        raise CoercionError(f"not a text value: {value!r}")
    return str(value)


def to_list(value) -> list:
    """A list as is, or comma-separated text split into trimmed items (empty text is [])."""
    if isinstance(value, list):
        return list(value)
    text = str(value).strip()
    return [item.strip() for item in text.split(",")] if text else []


COERCERS = {"str": to_str, "int": to_int, "float": to_float, "bool": to_bool, "list": to_list,
            "any": lambda value: value}


def coerce(kind: str, value):
    try:
        converter = COERCERS[kind]
    except KeyError:
        raise CoercionError(f"unknown kind: {kind}") from None
    return converter(value)


def matches(kind: str, value) -> bool:
    """Whether ``value`` already has ``kind`` (``None`` never matches; bools are not numbers)."""
    if kind == "any":
        return value is not None
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "str":
        return isinstance(value, str)
    if kind == "list":
        return isinstance(value, list)
    raise CoercionError(f"unknown kind: {kind}")


def kind_of(value) -> str:
    """The kind name of a value as stored in a tree."""
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "section"
    return "null" if value is None else "str"
