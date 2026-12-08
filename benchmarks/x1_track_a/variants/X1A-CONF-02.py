"""X1A-CONF-02 variants, written from the public task package (task.json, base, public checks)."""

_REFERENCES = '''def references(text: str) -> list[str]:
    """The paths referenced by ``text``, in order of appearance."""
    return [match.group(1).strip() for match in REFERENCE.finditer(text)]
'''
_REFERENCES_ESCAPED = '''TOKEN = re.compile(r"\\$\\$\\{|\\$\\{([^}]*)\\}")
ESCAPE = "$${"


def references(text: str) -> list[str]:
    """The paths referenced by ``text``, in order of appearance (escaped ``$${`` excluded)."""
    return [match.group(1).strip() for match in TOKEN.finditer(text) if match.group(0) != ESCAPE]
'''
_INTERPOLATE = '''    result = copy_tree(tree)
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
'''
_RESOLVER = '''    resolver = _Resolver(tree)
    result = resolver.node((), tree)
    refs: dict[str, list[str]] = {}
    for path, value in walk(tree):
        if path and isinstance(value, str) and references(value):
            refs[join_path(path)] = sorted(set(references(value)))
    return result, refs


class _Resolver:
    """Depth-first expansion with memoised leaves and a stack for cycle detection."""

    def __init__(self, tree):
        self.tree = tree
        self.done: dict = {}
        self.stack: list = []

    def value_at(self, path: str):
        value = get_path(self.tree, path, MISSING) if path else MISSING
        if value is MISSING:
            raise InterpolationError(f"unknown reference ${{{path}}}")
        return self.node(split_path(path), value)

    def node(self, parts: tuple, value):
        if isinstance(value, dict):
            return {key: self.node(parts + (key,), item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.node(parts + (index,), item) for index, item in enumerate(value)]
        if isinstance(value, str):
            return self.leaf(parts, value)
        return value

    def leaf(self, parts: tuple, text: str):
        key = join_path(parts)
        if key in self.done:
            return copy_tree(self.done[key])
        if key in self.stack:
            chain = self.stack[self.stack.index(key):] + [key]
            raise InterpolationError("reference cycle: " + " -> ".join(chain))
        self.stack.append(key)
        try:
            result = self.text(text)
        finally:
            self.stack.pop()
        self.done[key] = result
        return copy_tree(result)

    def text(self, text: str):
        whole = REFERENCE.fullmatch(text)
        if whole:
            return self.value_at(whole.group(1).strip())

        def replace(match):
            if match.group(0) == ESCAPE:
                return "${"
            return str(self.value_at(match.group(1).strip()))

        return TOKEN.sub(replace, text)
'''
_PATHS_IMPORT = "from paths import MISSING, copy_tree, get_path, join_path, set_path, walk\n"
_PATHS_IMPORT_FIXED = "from paths import MISSING, copy_tree, get_path, join_path, set_path, split_path, walk\n"
_LOAD = '''        tree = stack.resolve()
        tree, refs = interpolate(tree)
        if env:
            tree = apply_env(tree, env, prefix, schema)
'''
_LOAD_FIXED = '''        tree = stack.resolve()
        if env:
            tree = apply_env(tree, env, prefix, schema)
        tree, refs = interpolate(tree)
'''

VARIANTS = [
    {
        "name": "alt-memo-resolver",
        "kind": "alternative",
        "intent": "Load interpolates after env; a memoised depth-first resolver expands leaves on demand and reports the stack on a cycle.",
        "edits": [
            ("interpolate.py", _REFERENCES, _REFERENCES_ESCAPED),
            ("interpolate.py", _PATHS_IMPORT, _PATHS_IMPORT_FIXED),
            ("interpolate.py", _INTERPOLATE, _RESOLVER),
            ("config.py", _LOAD, _LOAD_FIXED),
        ],
    },
    {
        "name": "alt-dependency-order",
        "kind": "alternative",
        "intent": "Build the leaf dependency graph, order it depth-first (sorted), then expand each leaf against the partly expanded tree.",
        "edits": [
            ("interpolate.py", _REFERENCES, _REFERENCES_ESCAPED),
            ("interpolate.py", _PATHS_IMPORT, _PATHS_IMPORT_FIXED),
            ("interpolate.py", _INTERPOLATE, '''    pending = {join_path(path): value for path, value in walk(tree)
               if path and isinstance(value, str) and "${" in value}
    refs = {key: sorted(set(references(value))) for key, value in pending.items() if references(value)}
    graph = {}
    for key in pending:
        needs = set()
        for target in refs.get(key, ()):
            needs.update(other for other in pending if other == target or other.startswith(target + "."))
        graph[key] = sorted(needs)
    order: list[str] = []
    finished: set = set()

    def visit(key, trail):
        if key in finished:
            return
        if key in trail:
            raise InterpolationError("reference cycle: " + " -> ".join(trail[trail.index(key):] + [key]))
        trail.append(key)
        for need in graph[key]:
            visit(need, trail)
        trail.pop()
        finished.add(key)
        order.append(key)

    for key in sorted(pending):
        visit(key, [])
    result = copy_tree(tree)
    for key in order:
        set_path(result, split_path(key), _expand_escaped(pending[key], result))
    return result, refs


def _expand_escaped(text: str, tree):
    whole = REFERENCE.fullmatch(text)
    if whole:
        return copy_tree(_lookup(tree, whole.group(1).strip()))
    return TOKEN.sub(lambda m: "${" if m.group(0) == ESCAPE else str(_lookup(tree, m.group(1).strip())), text)
'''),
            ("config.py", _LOAD, _LOAD_FIXED),
        ],
    },
    {
        "name": "partial-order-only",
        "kind": "partial",
        "intent": "Interpolates after env but keeps single-level expansion. Violates: references resolve transitively, cycles, escapes.",
        "edits": [("config.py", _LOAD, _LOAD_FIXED)],
    },
    {
        "name": "partial-no-escape",
        "kind": "partial",
        "intent": "Transitive resolution with cycle detection but no $${ escape. Violates: $${ yields a literal ${.",
        "edits": [
            ("interpolate.py", _REFERENCES, _REFERENCES_ESCAPED.replace('TOKEN = re.compile(r"\\$\\$\\{|', 'TOKEN = re.compile(r"')),
            ("interpolate.py", _PATHS_IMPORT, _PATHS_IMPORT_FIXED),
            ("interpolate.py", _INTERPOLATE, _RESOLVER),
            ("config.py", _LOAD, _LOAD_FIXED),
        ],
    },
    {
        "name": "partial-escape-still-referenced",
        "kind": "partial",
        "intent": "Resolves escapes correctly but references() still reports escaped text as references. Violates: refs leave escaped text out.",
        "edits": [
            ("interpolate.py", _REFERENCES, _REFERENCES + '''

TOKEN = re.compile(r"\\$\\$\\{|\\$\\{([^}]*)\\}")
ESCAPE = "$${"
'''),
            ("interpolate.py", _PATHS_IMPORT, _PATHS_IMPORT_FIXED),
            ("interpolate.py", _INTERPOLATE, _RESOLVER),
            ("config.py", _LOAD, _LOAD_FIXED),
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
        "name": 'alt-independent-topological',
        "kind": 'alternative',
        "intent": "Independent (public-only session): env is applied before interpolation; interpolate builds a dependency graph (referenced sections are nodes that need their leaves), orders it with Kahn's algorithm and expands each leaf once against final values; leftover nodes give the cycle chain by DFS; a single token regex treats $${ as a literal escape.",
        "edits": [
            ('config.py',
             'Loading order: parse every layer, merge the layers in order, expand ``${...}`` references,\napply environment variables, then apply the schema (defaults and validation).\n',
             'Loading order: parse every layer, merge the layers in order, apply environment variables,\nexpand ``${...}`` references against those final values, then apply the schema (defaults and\nvalidation).\n'),
            ('config.py',
             '        tree, refs = interpolate(tree)\n',
             ''),
            ('config.py',
             '            tree = apply_env(tree, env, prefix, schema)\n        if schema is not None:\n',
             '            tree = apply_env(tree, env, prefix, schema)\n        tree, refs = interpolate(tree)\n        if schema is not None:\n'),
            ('interpolate.py',
             'raises ``InterpolationError``.\n',
             'raises ``InterpolationError``. ``$${`` is an escape: it stands for a literal ``${`` and starts\nno reference.\n\n``interpolate`` resolves references to the end: it builds the graph of which leaves (and\nwhich referenced sections) need which others, orders it topologically and expands each leaf\nonce against values that are already final. A cycle is reported as ``a -> b -> a``.\n'),
            ('interpolate.py',
             'REFERENCE = re.compile(r"\\$\\{([^}]*)\\}")\n\n',
             'REFERENCE = re.compile(r"\\$\\{([^}]*)\\}")\n# One token at a time: an escaped "$${" or a reference "${...}".\nTOKEN = re.compile(r"\\$\\$\\{|\\$\\{([^}]*)\\}")\nESCAPE = "$${"\n\n\ndef _tokens(text: str):\n    """Yield ``(match, path or None)`` for each escape (None) or reference in ``text``."""\n    for match in TOKEN.finditer(text):\n        yield match, (None if match.group(0) == ESCAPE else match.group(1).strip())\n\n'),
            ('interpolate.py',
             '    """The paths referenced by ``text``, in order of appearance."""\n    return [match.group(1).strip() for match in REFERENCE.finditer(text)]\n',
             '    """The paths referenced by ``text``, in order of appearance (escapes are not references)."""\n    return [path for _, path in _tokens(text) if path is not None]\n\n\ndef _whole(text: str):\n    """The path when ``text`` is exactly one reference, else None."""\n    match = TOKEN.fullmatch(text)\n    return match.group(1).strip() if match and match.group(0) != ESCAPE else None\n'),
            ('interpolate.py',
             '    whole = REFERENCE.fullmatch(text)\n    if whole:\n        return copy_tree(_lookup(tree, whole.group(1).strip()))\n    return REFERENCE.sub(lambda match: str(_lookup(tree, match.group(1).strip())), text)\n',
             '    whole = _whole(text)\n    if whole is not None:\n        return copy_tree(_lookup(tree, whole))\n    return TOKEN.sub(lambda m: "${" if m.group(0) == ESCAPE else str(_lookup(tree, m.group(1).strip())), text)\n\n\ndef _needs_work(value) -> bool:\n    return isinstance(value, str) and TOKEN.search(value) is not None\n\n\ndef _parts(name: str) -> tuple:\n    return tuple(int(part) if part.isdigit() else part for part in name.split("."))\n\n\ndef _graph(tree) -> tuple[dict, dict]:\n    """``(leaves, deps)``: leaf name -> raw text for the leaves to expand; node -> set of the\n    nodes it needs. A referenced section or list is a node of its own that needs its leaves."""\n    leaves = {join_path(path): value for path, value in walk(tree) if path and _needs_work(value)}\n    deps: dict[str, set] = {}\n    pending = sorted(leaves)\n    while pending:\n        node = pending.pop()\n        if node in deps:\n            continue\n        if node in leaves:\n            needed = set()\n            for path in references(leaves[node]):\n                target = _lookup(tree, path)\n                if isinstance(target, (dict, list)) or path in leaves:\n                    needed.add(path)\n        else:  # a referenced section or list\n            prefix = node + "."\n            needed = {leaf for leaf in leaves if leaf.startswith(prefix)}\n        deps[node] = needed\n        pending.extend(sorted(needed - set(deps)))\n    return leaves, deps\n\n\ndef _cycle(deps: dict, remaining: set) -> list[str]:\n    """One cycle among ``remaining`` nodes, first node repeated at the end."""\n    for start in sorted(remaining):\n        path, on_path, done = [start], {start}, set()\n        iterators = [iter(sorted(deps[start] & remaining))]\n        while iterators:\n            child = next(iterators[-1], None)\n            if child is None:\n                iterators.pop()\n                done.add(path[-1])\n                on_path.discard(path.pop())\n                continue\n            if child in on_path:\n                return path[path.index(child):] + [child]\n            if child not in done:\n                path.append(child)\n                on_path.add(child)\n                iterators.append(iter(sorted(deps[child] & remaining)))\n    return sorted(remaining)\n\n\ndef _order(deps: dict) -> list[str]:\n    """Kahn\'s algorithm; ready nodes are taken in sorted order."""\n    waiting = {node: set(needed) for node, needed in deps.items()}\n    users: dict[str, list] = {}\n    for node, needed in deps.items():\n        for target in needed:\n            users.setdefault(target, []).append(node)\n    ready = sorted(node for node, needed in waiting.items() if not needed)\n    order = []\n    while ready:\n        node = ready.pop(0)\n        order.append(node)\n        for user in users.get(node, ()):\n            waiting[user].discard(node)\n            if not waiting[user]:\n                ready.append(user)\n        ready.sort()\n    if len(order) != len(deps):\n        chain = _cycle(deps, set(deps) - set(order))\n        raise InterpolationError("reference cycle: " + " -> ".join(chain))\n    return order\n'),
            ('interpolate.py',
             '    """``(new tree, refs)``: every string leaf expanded against ``tree``; ``refs`` maps each\n    leaf path that had references to the sorted list of the paths it referenced."""\n',
             '    """``(new tree, refs)``: every string leaf expanded, to the end, against ``tree``; ``refs``\n    maps each leaf path that had references to the sorted list of the paths it referenced."""\n'),
            ('interpolate.py',
             '    refs: dict[str, list[str]] = {}\n    for path, value in walk(tree):\n        if not path or not isinstance(value, str):\n            continue\n        found = references(value)\n        if not found:\n            continue\n        refs[join_path(path)] = sorted(set(found))\n        set_path(result, path, expand(value, tree))\n',
             '    leaves, deps = _graph(tree)\n    for node in _order(deps):\n        if node in leaves:\n            set_path(result, _parts(node), expand(leaves[node], result))\n    refs = {}\n    for name, text in leaves.items():\n        found = references(text)\n        if found:\n            refs[name] = sorted(set(found))\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
