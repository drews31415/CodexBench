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


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-provenance-fold',
        "kind": 'alternative',
        "intent": "Independent (public-only session): one fold routine serves merge and a provenance map; !unset pops the key and forgets its provenance subtree, '<<' lists append to the list below (or start empty), and Config.origin reads LayerStack.origins() for paths still in the final tree, list items taking the list's origin.",
        "edits": [
            ('config.py',
             '        for layer in reversed(self.stack.layers):\n            if has_path(layer.tree, parts):\n                return layer.name\n        return None\n',
             '        if not has_path(self.tree, parts):\n            return None\n        # A list is set as a whole, so its items share the origin of the list.\n        for position, part in enumerate(parts):\n            if isinstance(part, int):\n                parts = parts[:position]\n                break\n        return self.stack.origins().get(parts)\n'),
            ('layers.py',
             '(``loader.UNSET``) is meant to remove a setting that an earlier layer made.\n',
             '(``loader.UNSET``) removes a setting that an earlier layer made, and a list whose first item\nis ``"<<"`` appends its other items to the earlier list.\n\nThe same fold can keep a provenance map (path tuple -> layer name) next to the tree, which\n``Config.origin`` reads.\n'),
            ('layers.py',
             '\nfrom paths import copy_tree\n',
             '\nfrom loader import UNSET\nfrom paths import copy_tree\n'),
            ('layers.py',
             'from paths import copy_tree\n\n',
             'from paths import copy_tree\n\nAPPEND_MARKER = "<<"\n_ABSENT = object()\n\n'),
            ('layers.py',
             '\ndef merge(base, override):\n',
             '\ndef _forget(origins, path: tuple) -> None:\n    for known in [known for known in origins if known[:len(path)] == path]:\n        del origins[known]\n\n\ndef _fold(base, override, layer=None, origins=None, path: tuple = ()):\n    """``override`` over ``base`` (``_ABSENT`` when there is nothing below). With ``origins``,\n    every path the override sets is recorded as coming from ``layer``."""\n    if isinstance(override, dict):\n        if isinstance(base, dict):\n            result = {key: copy_tree(value) for key, value in base.items()}\n        else:\n            result = {}\n            if origins is not None:\n                _forget(origins, path)\n        for key, value in override.items():\n            child = path + (key,)\n            if value is UNSET:\n                result.pop(key, None)\n                if origins is not None:\n                    _forget(origins, child)\n                continue\n            result[key] = _fold(result.get(key, _ABSENT), value, layer, origins, child)\n        if origins is not None:\n            origins[path] = layer\n        return result\n    if origins is not None:\n        _forget(origins, path)\n        origins[path] = layer\n    if isinstance(override, list):\n        if override[:1] == [APPEND_MARKER]:\n            head = copy_tree(base) if isinstance(base, list) else []\n            return head + [_scrub(item) for item in override[1:] if item is not UNSET]\n        return [_scrub(item) for item in override if item is not UNSET]\n    return copy_tree(override)\n\n\ndef _scrub(item):\n    """A list item as written, with any ``!unset`` keys of nested sections dropped."""\n    return _fold(_ABSENT, item) if isinstance(item, dict) else copy_tree(item)\n\n\ndef merge(base, override):\n'),
            ('layers.py',
             '    if isinstance(base, dict) and isinstance(override, dict):\n        result = {key: copy_tree(value) for key, value in base.items()}\n        for key, value in override.items():\n            result[key] = merge(result[key], value) if key in result else copy_tree(value)\n        return result\n    return copy_tree(override)\n',
             '    return _fold(base, override)\n'),
            ('layers.py',
             '\n    def remove(self, name: str) -> Layer:\n',
             '\n    def origins(self) -> dict:\n        """Path tuple -> name of the layer that last set it, for the merged tree."""\n        result: dict = {}\n        origins: dict = {}\n        for layer in self.layers:\n            result = _fold(result, layer.tree, layer.name, origins)\n        origins.pop((), None)\n        return origins\n\n    def remove(self, name: str) -> Layer:\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
