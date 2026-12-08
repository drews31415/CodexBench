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
