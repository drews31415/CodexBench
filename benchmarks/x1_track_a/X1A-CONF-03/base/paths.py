"""Dotted paths into configuration trees.

A tree is made of dicts (string keys), lists and scalar leaves. A path is written
``db.replicas.0.host``; a part made only of digits is a list index. Every module that
addresses part of a tree goes through these helpers.
"""

from conf_errors import ConfError

MISSING = object()
_RAISE = object()


def split_path(path) -> tuple:
    """``"a.b.0"`` -> ``("a", "b", 0)``; tuples and lists are returned as tuples."""
    if isinstance(path, (tuple, list)):
        return tuple(path)
    if not isinstance(path, str) or not path:
        raise ConfError(f"bad path: {path!r}")
    parts = []
    for part in path.split("."):
        if not part:
            raise ConfError(f"empty part in path {path!r}")
        parts.append(int(part) if part.isdigit() else part)
    return tuple(parts)


def join_path(parts) -> str:
    return ".".join(str(part) for part in parts)


def _child(node, key):
    if isinstance(node, dict) and isinstance(key, str):
        return node.get(key, MISSING)
    if isinstance(node, list) and isinstance(key, int):
        return node[key] if 0 <= key < len(node) else MISSING
    return MISSING


def get_path(tree, path, default=_RAISE):
    """The value at ``path``; ``default`` when there is none (``ConfError`` without a default)."""
    node = tree
    for key in split_path(path):
        node = _child(node, key)
        if node is MISSING:
            if default is _RAISE:
                raise ConfError(f"no value at {join_path(split_path(path))}")
            return default
    return node


def has_path(tree, path) -> bool:
    return get_path(tree, path, MISSING) is not MISSING


def set_path(tree, path, value) -> None:
    """Set a value, creating missing containers: a dict, or a list when the next part is an
    index. A list index may be at most the list length (equal appends)."""
    parts = split_path(path)
    node = tree
    for position, key in enumerate(parts):
        last = position == len(parts) - 1
        new = value if last else ([] if isinstance(parts[position + 1], int) else {})
        if isinstance(node, dict):
            if not isinstance(key, str):
                raise ConfError(f"{join_path(parts[:position + 1])}: a section needs a name, not an index")
            if last or not isinstance(node.get(key), (dict, list)):
                node[key] = new
            node = node[key]
        elif isinstance(node, list):
            if not isinstance(key, int):
                raise ConfError(f"{join_path(parts[:position])} is a list")
            if key > len(node):
                raise ConfError(f"{join_path(parts[:position + 1])}: index past the end")
            if key == len(node):
                node.append(new)
            elif last or not isinstance(node[key], (dict, list)):
                node[key] = new
            node = node[key]
        else:
            raise ConfError(f"{join_path(parts[:position])} is not a section")


def delete_path(tree, path) -> bool:
    """Remove the value at ``path``; ``False`` when there is none."""
    parts = split_path(path)
    parent = get_path(tree, parts[:-1], None) if len(parts) > 1 else tree
    key = parts[-1]
    if isinstance(parent, dict) and key in parent:
        del parent[key]
        return True
    if isinstance(parent, list) and isinstance(key, int) and 0 <= key < len(parent):
        del parent[key]
        return True
    return False


def walk(tree, prefix: tuple = ()):
    """Yield ``(path tuple, leaf)`` for every leaf; dict keys sorted, lists in order. Empty
    dicts and lists are leaves."""
    if isinstance(tree, dict) and tree:
        for key in sorted(tree):
            yield from walk(tree[key], prefix + (key,))
    elif isinstance(tree, list) and tree:
        for index, item in enumerate(tree):
            yield from walk(item, prefix + (index,))
    else:
        yield prefix, tree


def flatten(tree) -> dict:
    """``{"a.b": leaf}`` for every leaf."""
    return {join_path(path): value for path, value in walk(tree) if path}


def copy_tree(tree):
    if isinstance(tree, dict):
        return {key: copy_tree(value) for key, value in tree.items()}
    if isinstance(tree, list):
        return [copy_tree(item) for item in tree]
    return tree
