"""The configuration text format.

::

    # comment
    name = "shop"
    debug = false
    [db]
    host = "localhost"
    port = 5432
    replicas = ["r1", "r2"]
    password = !unset

``[a.b]`` starts a section (numeric parts address list items); ``key = value`` sets a key
of the current section and keys may be dotted. Values are double-quoted strings (escapes
a backslash before a quote, a backslash or n), integers, floats, ``true``, ``false``, ``null``, lists of
those in brackets, or the marker ``!unset`` (see ``layers``).
"""

import re

from conf_errors import ConfError, ParseError
from paths import set_path, split_path

KEY = re.compile(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*")
NUMBER = re.compile(r"[+-]?\d+(\.\d+)?")


class Unset:
    """The ``!unset`` marker."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "!unset"


UNSET = Unset()


def _string(text: str, line: int) -> tuple[str, str]:
    """Parse a quoted string at the start of ``text``; return ``(value, rest)``."""
    chars = []
    index = 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            escaped = text[index + 1:index + 2]
            mapping = {'"': '"', "\\": "\\", "n": "\n"}
            if escaped not in mapping:
                raise ParseError(line, f"bad escape after a backslash: {escaped!r}")
            chars.append(mapping[escaped])
            index += 2
            continue
        if char == '"':
            return "".join(chars), text[index + 1:]
        chars.append(char)
        index += 1
    raise ParseError(line, "unclosed string")


def _scalar(text: str, line: int):
    if text == "true":
        return True
    if text == "false":
        return False
    if text == "null":
        return None
    if NUMBER.fullmatch(text):
        return float(text) if "." in text else int(text)
    raise ParseError(line, f"bad value: {text}")


def parse_value(text: str, line: int = 0):
    text = text.strip()
    if text == "!unset":
        return UNSET
    if text.startswith('"'):
        value, rest = _string(text, line)
        if rest.strip():
            raise ParseError(line, f"text after string: {rest.strip()}")
        return value
    if text.startswith("["):
        if not text.endswith("]"):
            raise ParseError(line, "unclosed list")
        return _list(text[1:-1], line)
    return _scalar(text, line)


def _list(body: str, line: int) -> list:
    items = []
    rest = body.strip()
    while rest:
        if rest.startswith('"'):
            value, rest = _string(rest, line)
        else:
            raw, _, rest = rest.partition(",")
            value = _scalar(raw.strip(), line)
            items.append(value)
            rest = rest.strip()
            continue
        items.append(value)
        rest = rest.strip()
        if rest.startswith(","):
            rest = rest[1:].strip()
        elif rest:
            raise ParseError(line, f"expected a comma in list: {rest}")
    return items


def _strip_comment(text: str) -> str:
    in_string = False
    for index, char in enumerate(text):
        if char == '"' and (index == 0 or text[index - 1] != "\\"):
            in_string = not in_string
        elif char == "#" and not in_string:
            return text[:index]
    return text


def loads(text: str) -> dict:
    tree: dict = {}
    section: tuple = ()
    for number, raw in enumerate(text.splitlines(), start=1):
        line = _strip_comment(raw).strip()
        if not line:
            continue
        if line.startswith("["):
            if not line.endswith("]") or not KEY.fullmatch(line[1:-1].strip()):
                raise ParseError(number, f"bad section: {line}")
            section = split_path(line[1:-1].strip())
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not KEY.fullmatch(key):
            raise ParseError(number, f"expected key = value: {line}")
        try:
            set_path(tree, section + split_path(key), parse_value(value, number))
        except ConfError as exc:
            if isinstance(exc, ParseError):
                raise
            raise ParseError(number, str(exc)) from None
    return tree
