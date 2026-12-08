"""Writing trees back in the ``loader`` text format.

Top-level settings come first, then one ``[section]`` per nested dict (and per dict inside
a list, as ``[name.0]``), keys sorted. ``loads(dumps(tree)) == tree`` for trees of
strings, ints, floats, bools, ``None`` and lists of those, except that empty sections are
not written.
"""

from paths import flatten, join_path

BACKSLASH = chr(92)


def quote(text: str) -> str:
    escaped = text.replace(BACKSLASH, BACKSLASH * 2).replace('"', BACKSLASH + '"').replace("\n", BACKSLASH + "n")
    return '"' + escaped + '"'


def format_value(value) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        text = repr(value)
        if "e" in text or "inf" in text or "nan" in text:
            raise ValueError(f"cannot write the number {text}")
        return text
    if isinstance(value, str):
        return quote(value)
    if isinstance(value, list):
        return "[" + ", ".join(format_value(item) for item in value) + "]"
    if repr(value) == "!unset":
        return "!unset"
    raise ValueError(f"cannot write {value!r}")


def _is_section(value) -> bool:
    return isinstance(value, dict) or (isinstance(value, list) and any(isinstance(i, dict) for i in value))


def _emit(node: dict, path: tuple, lines: list) -> None:
    simple = [(key, node[key]) for key in sorted(node) if not _is_section(node[key])]
    if path and simple:
        if lines:
            lines.append("")
        lines.append(f"[{join_path(path)}]")
    lines.extend(f"{key} = {format_value(value)}" for key, value in simple)
    for key in sorted(node):
        value = node[key]
        if isinstance(value, dict):
            _emit(value, path + (key,), lines)
        elif _is_section(value):
            for index, item in enumerate(value):
                if not isinstance(item, dict):
                    raise ValueError(f"{join_path(path + (key,))}: cannot mix sections and values in a list")
                _emit(item, path + (key, index), lines)


def dumps(tree: dict) -> str:
    lines: list[str] = []
    _emit(tree, (), lines)
    return "\n".join(lines) + "\n" if lines else ""


def dump_flat(tree: dict) -> list[str]:
    """``path = value`` lines, one per leaf, sorted by path."""
    return [f"{path} = {format_value(value)}" for path, value in sorted(flatten(tree).items())]
