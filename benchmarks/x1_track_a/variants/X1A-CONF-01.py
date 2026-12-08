"""X1A-CONF-01 variants, written from the public task package (task.json, base, public checks)."""

_MERGE = '''    if isinstance(base, dict) and isinstance(override, dict):
        result = {key: copy_tree(value) for key, value in base.items()}
        for key, value in override.items():
            result[key] = merge(result[key], value) if key in result else copy_tree(value)
        return result
    return copy_tree(override)
'''
_MERGE_FIXED = '''    if isinstance(override, list) and override[:1] == [APPEND]:
        head = copy_tree(base) if isinstance(base, list) else []
        return head + copy_tree(override[1:])
    if isinstance(override, dict):
        result = {key: copy_tree(value) for key, value in base.items()} if isinstance(base, dict) else {}
        for key, value in override.items():
            if value is UNSET:
                result.pop(key, None)
            else:
                result[key] = merge(result.get(key, _ABSENT), value)
        return result
    return copy_tree(override)
'''
_IMPORTS = "from paths import copy_tree\n"
_IMPORTS_FIXED = "from loader import UNSET\nfrom paths import copy_tree\n\nAPPEND = \"<<\"\n_ABSENT = object()\n"
_ORIGIN = '''        for layer in reversed(self.stack.layers):
            if has_path(layer.tree, parts):
                return layer.name
        return None
'''
_SCAN = '''        if not has_path(self.tree, parts):
            return None
        cut = parts
        for index, part in enumerate(parts):
            if isinstance(part, int):
                cut = parts[:index]
                break
        for layer in reversed(self.stack.layers):
            for size in range(1, len(cut) + 1):
                value = get_path(layer.tree, cut[:size], MISSING)
                if value is MISSING:
                    break
                if value is UNSET:
                    return None
            if has_path(layer.tree, cut):
                return layer.name
        return None
'''

VARIANTS = [
    {
        "name": "alt-replay-origins",
        "kind": "alternative",
        "intent": "merge drops UNSET keys and appends '<<' lists; origin replays the layers into a path -> layer table.",
        "edits": [
            ("layers.py", _IMPORTS, _IMPORTS_FIXED),
            ("layers.py", _MERGE, _MERGE_FIXED),
            ("config.py", "from loader import loads\n", "from loader import UNSET, loads\n"),
            ("config.py", _ORIGIN, '''        if not has_path(self.tree, parts):
            return None
        while any(isinstance(part, int) for part in parts):
            parts = parts[:-1]
        table: dict = {}
        for layer in self.stack.layers:
            for leaf, value in _settings(layer.tree):
                for known in [p for p in table if p[:len(leaf)] == leaf or leaf[:len(p)] == p]:
                    del table[known]
                if value is not UNSET:
                    table[leaf] = layer.name
        return table.get(parts)
'''),
            ("config.py", "class Config:", '''def _settings(tree, prefix=()):
    """``(path, value)`` for every non-section value of a layer tree (lists are values)."""
    for key, value in tree.items():
        if isinstance(value, dict):
            yield from _settings(value, prefix + (key,))
        else:
            yield prefix + (key,), value


class Config:'''),
        ],
    },
    {
        "name": "alt-reverse-scan",
        "kind": "alternative",
        "intent": "merge handles markers per value; origin scans layers from the last, stopping at an UNSET on the way, with list items mapped to their list.",
        "edits": [
            ("layers.py", _IMPORTS, "from loader import UNSET\nfrom paths import copy_tree\n"),
            ("layers.py", _MERGE, '''    if _appends(override):
        return (copy_tree(base) if isinstance(base, list) else []) + copy_tree(override[1:])
    if isinstance(override, dict):
        result = copy_tree(base) if isinstance(base, dict) else {}
        for key in override:
            if override[key] is UNSET:
                if key in result:
                    del result[key]
                continue
            result[key] = merge(result[key] if key in result else None, override[key])
        return result
    return copy_tree(override)


def _appends(value) -> bool:
    return isinstance(value, list) and len(value) > 0 and value[0] == "<<"
'''),
            ("config.py", "from loader import loads\n", "from loader import UNSET, loads\n"),
            ("config.py", _ORIGIN, _SCAN),
        ],
    },
    {
        "name": "partial-merge-only",
        "kind": "partial",
        "intent": "Fixes merge but origin still reports the layer that holds the !unset marker. Violates: removed settings have no origin.",
        "edits": [
            ("layers.py", _IMPORTS, _IMPORTS_FIXED),
            ("layers.py", _MERGE, _MERGE_FIXED),
        ],
    },
    {
        "name": "partial-unset-only",
        "kind": "partial",
        "intent": "Handles !unset in merge and origin but not '<<' lists. Violates: '<<' appends to the list below.",
        "edits": [
            ("layers.py", _IMPORTS, "from loader import UNSET\nfrom paths import copy_tree\n"),
            ("layers.py", _MERGE, '''    if isinstance(override, dict):
        result = copy_tree(base) if isinstance(base, dict) else {}
        for key, value in override.items():
            if value is UNSET:
                result.pop(key, None)
            else:
                result[key] = merge(result.get(key), value)
        return result
    return copy_tree(override)
'''),
            ("config.py", "from loader import loads\n", "from loader import UNSET, loads\n"),
            ("config.py", _ORIGIN, _SCAN),
        ],
    },
    {
        "name": "partial-item-origin",
        "kind": "partial",
        "intent": "Scans layers for the item path itself instead of its list. Violates: a list item has the origin of its list.",
        "edits": [
            ("layers.py", _IMPORTS, _IMPORTS_FIXED),
            ("layers.py", _MERGE, _MERGE_FIXED),
            ("config.py", "from loader import loads\n", "from loader import UNSET, loads\n"),
            ("config.py", _ORIGIN, '''        if not has_path(self.tree, parts):
            return None
        for layer in reversed(self.stack.layers):
            for size in range(1, len(parts) + 1):
                value = get_path(layer.tree, parts[:size], MISSING)
                if value is MISSING:
                    break
                if value is UNSET:
                    return None
            if has_path(layer.tree, parts):
                return layer.name
        return None
'''),
        ],
    },
]
