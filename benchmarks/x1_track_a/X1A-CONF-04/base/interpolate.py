"""``${path}`` references inside string values.

A string that is exactly one reference takes the referenced value as is (keeping its kind);
references inside longer text are replaced by ``str(value)``. A reference to a missing path
raises ``InterpolationError``.
"""

import re

from conf_errors import InterpolationError
from paths import MISSING, copy_tree, get_path, join_path, set_path, walk

REFERENCE = re.compile(r"\$\{([^}]*)\}")


def references(text: str) -> list[str]:
    """The paths referenced by ``text``, in order of appearance."""
    return [match.group(1).strip() for match in REFERENCE.finditer(text)]


def _lookup(tree, path: str):
    value = get_path(tree, path, MISSING) if path else MISSING
    if value is MISSING:
        raise InterpolationError(f"unknown reference ${{{path}}}")
    return value


def expand(text: str, tree):
    """``text`` with its references replaced by values from ``tree``."""
    whole = REFERENCE.fullmatch(text)
    if whole:
        return copy_tree(_lookup(tree, whole.group(1).strip()))
    return REFERENCE.sub(lambda match: str(_lookup(tree, match.group(1).strip())), text)


def interpolate(tree) -> tuple[dict, dict]:
    """``(new tree, refs)``: every string leaf expanded against ``tree``; ``refs`` maps each
    leaf path that had references to the sorted list of the paths it referenced."""
    result = copy_tree(tree)
    refs: dict[str, list[str]] = {}
    for path, value in walk(tree):
        if not path or not isinstance(value, str):
            continue
        found = references(value)
        if not found:
            continue
        refs[join_path(path)] = sorted(set(found))
        set_path(result, path, expand(value, tree))
    return result, refs


def dependents(refs: dict, path: str) -> list[str]:
    """Leaf paths whose value referenced ``path`` (directly), sorted."""
    return sorted(leaf for leaf, targets in refs.items() if path in targets)
