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


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-taint-queue',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): redact.taint pushes secrecy forward through a reverse index of Config.refs with a work queue (referencing a secret, a section holding one, or a path inside one); is_covered applies the ancestor rule in report() and diff(), diff masks added/removed/changed alike, and as_dict masks only outermost secret paths.',
        "edits": [
            ('config.py',
             'from redact import MASK, redact, secret_paths\n',
             'from redact import MASK, is_covered, redact, secret_paths, taint\n'),
            ('config.py',
             '        return secret_paths(self.tree, self.schema)\n',
             '        """Secret by schema or name, plus values derived from a secret through ``self.refs``."""\n        return taint(secret_paths(self.tree, self.schema), self.refs)\n'),
            ('config.py',
             '        return redact(self.tree, self.secrets()) if redacted else copy_tree(self.tree)\n',
             '        if not redacted:\n            return copy_tree(self.tree)\n        secrets = self.secrets()\n        # Mask a secret section once; its own secret leaves are already inside the mask.\n        outermost = {path for path in secrets\n                     if not any(is_covered(join_path(split_path(path)[:end]), secrets)\n                                for end in range(1, len(split_path(path))))}\n        return redact(self.tree, outermost)\n'),
            ('config.py',
             '            shown = repr(MASK).replace("\'", \'"\') if path in hidden else value\n',
             '            shown = repr(MASK).replace("\'", \'"\') if is_covered(path, hidden) else value\n'),
            ('diff.py',
             'from redact import MASK\n',
             'from redact import MASK, is_covered\n'),
            ('diff.py',
             '    """Changes from ``old`` to ``new``, sorted by path. Values of paths in ``secrets`` are\n    shown as ``MASK``."""\n',
             '    """Changes from ``old`` to ``new``, sorted by path. Values of paths in ``secrets`` (or\n    under one of them) are shown as ``MASK`` in every kind of change."""\n'),
            ('diff.py',
             '    for path in sorted(set(before) | set(after)):\n        if path not in after:\n',
             '    for path in sorted(set(before) | set(after)):\n        masked = is_covered(path, hidden)\n        if path not in after:\n'),
            ('diff.py',
             '            changes.append(Change(path, "removed", before[path]))\n',
             '            changes.append(Change(path, "removed", MASK if masked else before[path]))\n'),
            ('diff.py',
             '            changes.append(Change(path, "added", None, after[path]))\n',
             '            changes.append(Change(path, "added", None, MASK if masked else after[path]))\n'),
            ('diff.py',
             '            if path in hidden:\n',
             '            if masked:\n'),
            ('redact.py',
             '``SECRET_WORDS`` (``db_password``, ``api_token``, ...). Secret values are shown as ``MASK``.\n"""\n',
             '``SECRET_WORDS`` (``db_password``, ``api_token``, ...). Secret values are shown as ``MASK``.\n\nA value built from a secret through ``${...}`` references is secret too: ``taint`` pushes\nsecrecy forward along a reverse index of the references, one queue item at a time. A path\ncounts as secret when it or one of its ancestors is in the secret set (``is_covered``).\n"""\n'),
            ('redact.py',
             '"""\n\n',
             '"""\n\nfrom collections import deque\n\n'),
            ('redact.py',
             '\ndef redact(tree, secrets) -> dict:\n',
             '\ndef _lineage(path) -> list[str]:\n    """``"a.b.c"`` -> ``["a", "a.b", "a.b.c"]``."""\n    parts = split_path(path)\n    return [join_path(parts[:end]) for end in range(1, len(parts) + 1)]\n\n\ndef is_covered(path, secrets) -> bool:\n    """Whether ``path`` or one of its ancestors is in ``secrets``."""\n    return any(step in secrets for step in _lineage(path))\n\n\ndef taint(found, refs) -> set[str]:\n    """``found`` plus every leaf of ``refs`` (leaf -> referenced paths) that referenced a\n    secret path, a section holding a secret, or a path inside a secret, at any depth."""\n    readers: dict[str, list[str]] = {}\n    for leaf, targets in refs.items():\n        for target in targets:\n            readers.setdefault(target, []).append(leaf)\n    secret = set(found)\n    queue = deque(sorted(secret))\n    while queue:\n        current = queue.popleft()\n        touched = set(_lineage(current))\n        touched.update(target for target in readers if target.startswith(current + "."))\n        for target in sorted(touched):\n            for leaf in readers.get(target, ()):\n                if leaf not in secret:\n                    secret.add(leaf)\n                    queue.append(leaf)\n    return secret\n\n\ndef redact(tree, secrets) -> dict:\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
