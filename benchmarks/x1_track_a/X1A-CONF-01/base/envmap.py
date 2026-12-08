"""Settings from environment variables.

``APP__DB__HOST=x`` sets ``db.host`` (prefix ``APP``; parts separated by ``__`` and
lowercased). Variables are applied in name order.
"""

from conf_errors import ConfError
from paths import copy_tree, join_path, set_path

SEPARATOR = "__"


def env_entries(env: dict, prefix: str = "APP") -> list[tuple[tuple, str]]:
    """``(path parts, text)`` for every variable with the prefix, in variable-name order."""
    start = prefix + SEPARATOR
    entries = []
    for name in sorted(env):
        if not name.startswith(start):
            continue
        parts = name[len(start):].split(SEPARATOR)
        if not all(parts):
            raise ConfError(f"bad variable name: {name}")
        entries.append((tuple(part.lower() for part in parts), env[name]))
    return entries


def apply_env(tree, env: dict, prefix: str = "APP", schema=None) -> dict:
    """A copy of ``tree`` with the variables applied."""
    result = copy_tree(tree)
    for parts, text in env_entries(env, prefix):
        set_path(result, parts, text)
    return result


def describe_env(env: dict, prefix: str = "APP") -> list[str]:
    """``VARIABLE -> path`` lines for the variables that apply."""
    start = prefix + SEPARATOR
    return [f"{name} -> {join_path(parts)}"
            for name, (parts, _) in zip(sorted(n for n in env if n.startswith(start)), env_entries(env, prefix))]
