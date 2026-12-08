"""Hiding secret values.

A leaf is secret when a schema field marks it secret, or when its key ends with one of
``SECRET_WORDS`` (``db_password``, ``api_token``, ...). Secret values are shown as ``MASK``.
"""

from paths import copy_tree, join_path, set_path, split_path, walk

MASK = "***"
SECRET_WORDS = ("password", "secret", "token", "apikey", "api_key")


def is_secret_key(key) -> bool:
    return isinstance(key, str) and key.lower().endswith(SECRET_WORDS)


def secret_paths(tree, schema=None) -> set[str]:
    """Paths of the secret leaves of ``tree``."""
    patterns = schema.secret_patterns() if schema is not None else []
    found = set()
    for path, _ in walk(tree):
        if not path:
            continue
        if is_secret_key(path[-1]) or any(
                len(p) == len(path) and all(a == "*" or a == b for a, b in zip(p, path)) for p in patterns):
            found.add(join_path(path))
    return found


def redact(tree, secrets) -> dict:
    """A copy of ``tree`` with the leaves at ``secrets`` replaced by ``MASK``."""
    result = copy_tree(tree)
    for path in sorted(secrets):
        parts = split_path(path)
        try:
            set_path(result, parts, MASK)
        except Exception:
            continue
    return result


def mask(value, secret: bool):
    return MASK if secret else value
