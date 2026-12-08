"""X1A-CONF-03 variants, written from the public task package (task.json, base, public checks)."""

_SECRET_PATHS = '''def secret_paths(tree, schema=None) -> set[str]:
    """Paths of the secret leaves of ``tree``."""
'''
_SECRET_RETURN = '''            found.add(join_path(path))
    return found
'''
_DIFF_LOOP = '''        if path not in after:
            changes.append(Change(path, "removed", before[path]))
        elif path not in before:
            changes.append(Change(path, "added", None, after[path]))
        elif before[path] != after[path] or type(before[path]) is not type(after[path]):
            if path in hidden:
                changes.append(Change(path, "changed", MASK, MASK))
            else:
                changes.append(Change(path, "changed", before[path], after[path]))
'''
_DIFF_LOOP_FIXED = '''        secret = any(path == s or path.startswith(s + ".") for s in hidden)
        if path not in after:
            changes.append(Change(path, "removed", MASK if secret else before[path]))
        elif path not in before:
            changes.append(Change(path, "added", None, MASK if secret else after[path]))
        elif before[path] != after[path] or type(before[path]) is not type(after[path]):
            if secret:
                changes.append(Change(path, "changed", MASK, MASK))
            else:
                changes.append(Change(path, "changed", before[path], after[path]))
'''
_CONFIG_SECRETS = '''    def secrets(self) -> set[str]:
        return secret_paths(self.tree, self.schema)
'''
_REPORT_HIDDEN = '''            shown = repr(MASK).replace("'", '"') if path in hidden else value
'''
_REPORT_HIDDEN_FIXED = '''            secret = any(path == s or path.startswith(s + ".") for s in hidden)
            shown = repr(MASK).replace("'", '"') if secret else value
'''

_CONFIG_IMPORT = "from redact import MASK, redact, secret_paths\n"
_CONFIG_IMPORT_FIXED = "from redact import MASK, derived_secrets, redact, secret_paths\n"

VARIANTS = [
    {
        "name": "alt-closure-in-redact",
        "kind": "alternative",
        "intent": "a new redact.derived_secrets grows the secret set to a fixed point over refs; diff masks every kind of change.",
        "edits": [
            ("redact.py", _SECRET_RETURN, '''            found.add(join_path(path))
    return found


def derived_secrets(found, refs) -> set[str]:
    """``found`` plus every setting whose references reach a secret path or section."""
    found = set(found)
    changed = bool(refs)
    while changed:
        changed = False
        for leaf, targets in sorted((refs or {}).items()):
            if leaf in found:
                continue
            if any(t in found or any(s.startswith(t + ".") for s in found) for t in targets):
                found.add(leaf)
                changed = True
    return found
'''),
            ("diff.py", _DIFF_LOOP, _DIFF_LOOP_FIXED),
            ("config.py", _CONFIG_IMPORT, _CONFIG_IMPORT_FIXED),
            ("config.py", _CONFIG_SECRETS, '''    def secrets(self) -> set[str]:
        return derived_secrets(secret_paths(self.tree, self.schema), self.refs)
'''),
            ("config.py", _REPORT_HIDDEN, _REPORT_HIDDEN_FIXED),
        ],
    },
    {
        "name": "alt-dependents-walk",
        "kind": "alternative",
        "intent": "Config walks interpolate.dependents breadth-first from every secret and its parents; diff uses a masking helper.",
        "edits": [
            ("config.py", "from interpolate import interpolate\n", "from interpolate import dependents, interpolate\n"),
            ("config.py", _CONFIG_SECRETS, '''    def secrets(self) -> set[str]:
        found = set(secret_paths(self.tree, self.schema))
        queue = sorted(found)
        while queue:
            path = queue.pop(0)
            parts = path.split(".")
            for size in range(1, len(parts) + 1):
                for leaf in dependents(self.refs, ".".join(parts[:size])):
                    if leaf not in found:
                        found.add(leaf)
                        queue.append(leaf)
        return found
'''),
            ("config.py", _REPORT_HIDDEN, _REPORT_HIDDEN_FIXED),
            ("diff.py", '''def diff(old, new, secrets=()) -> list[Change]:''', '''def _shown(path: str, value, hidden) -> object:
    for secret in hidden:
        if path == secret or path.startswith(secret + "."):
            return MASK
    return value


def diff(old, new, secrets=()) -> list[Change]:'''),
            ("diff.py", _DIFF_LOOP, '''        if path not in after:
            changes.append(Change(path, "removed", _shown(path, before[path], hidden)))
        elif path not in before:
            changes.append(Change(path, "added", None, _shown(path, after[path], hidden)))
        elif before[path] != after[path] or type(before[path]) is not type(after[path]):
            changes.append(Change(path, "changed", _shown(path, before[path], hidden),
                                  _shown(path, after[path], hidden)))
'''),
        ],
    },
    {
        "name": "partial-diff-only",
        "kind": "partial",
        "intent": "Masks every kind of diff entry but finds no derived secrets. Violates: values built from secrets are secret.",
        "edits": [
            ("diff.py", _DIFF_LOOP, _DIFF_LOOP_FIXED),
            ("config.py", _REPORT_HIDDEN, _REPORT_HIDDEN_FIXED),
        ],
    },
    {
        "name": "partial-one-step",
        "kind": "partial",
        "intent": "Marks settings that reference a named secret directly, but not through other derived values. Violates: derivation over several steps.",
        "edits": [
            ("redact.py", _SECRET_RETURN, '''            found.add(join_path(path))
    return found


def derived_secrets(found, refs) -> set[str]:
    """``found`` plus settings that reference one of ``found`` directly."""
    direct = set(found)
    result = set(found)
    for leaf, targets in (refs or {}).items():
        if any(t in direct for t in targets):
            result.add(leaf)
    return result
'''),
            ("diff.py", _DIFF_LOOP, _DIFF_LOOP_FIXED),
            ("config.py", _CONFIG_IMPORT, _CONFIG_IMPORT_FIXED),
            ("config.py", _CONFIG_SECRETS, '''    def secrets(self) -> set[str]:
        return derived_secrets(secret_paths(self.tree, self.schema), self.refs)
'''),
        ],
    },
    {
        "name": "partial-exact-paths",
        "kind": "partial",
        "intent": "Finds derived secrets but masks only exact secret paths, not leaves under a secret section. Violates: a parent in secrets() hides its leaves.",
        "edits": [
            ("redact.py", _SECRET_RETURN, '''            found.add(join_path(path))
    return found


def derived_secrets(found, refs) -> set[str]:
    """``found`` plus settings derived from it through references."""
    found = set(found)
    grew = True
    while grew and refs:
        grew = False
        for leaf, targets in refs.items():
            if leaf not in found and any(t in found or any(s.startswith(t + ".") for s in found) for t in targets):
                found.add(leaf)
                grew = True
    return found
'''),
            ("diff.py", _DIFF_LOOP, _DIFF_LOOP.replace('''            changes.append(Change(path, "removed", before[path]))''', '''            changes.append(Change(path, "removed", MASK if path in hidden else before[path]))''').replace(
                '''            changes.append(Change(path, "added", None, after[path]))''',
                '''            changes.append(Change(path, "added", None, MASK if path in hidden else after[path]))''')),
            ("config.py", _CONFIG_IMPORT, _CONFIG_IMPORT_FIXED),
            ("config.py", _CONFIG_SECRETS, '''    def secrets(self) -> set[str]:
        return derived_secrets(secret_paths(self.tree, self.schema), self.refs)
'''),
        ],
    },
]
