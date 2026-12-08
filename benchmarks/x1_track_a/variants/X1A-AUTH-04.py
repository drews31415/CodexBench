"""X1A-AUTH-04 variants, written from the public task package (task.json, base, public checks)."""

_EXTEND = '''        role = self.get(name)
        for parent in inherits:
            if parent not in self._roles:
                raise UnknownRole(parent)
        merged = tuple(dict.fromkeys(role.inherits + tuple(inherits)))
'''
_LOOP = '''        granted = self.effective_permissions(user)
        owner = _owner_of(resource)
        for pattern in sorted(granted):
'''

VARIANTS = [
    {
        "name": "alt-ancestor-check",
        "kind": "alternative",
        "intent": "Cycle when name is a new parent or one of its ancestors; denies collected first and checked with matches().",
        "edits": [
            ("roles.py", "from auth_errors import UnknownRole\n", "from auth_errors import RoleCycleError, UnknownRole\n"),
            ("roles.py", _EXTEND, '''        role = self.get(name)
        for parent in inherits:
            if parent not in self._roles:
                raise UnknownRole(parent)
        for parent in inherits:
            if parent == name or name in self.ancestors(parent):
                raise RoleCycleError(f"{name} -> {parent}")
        merged = tuple(dict.fromkeys(role.inherits + tuple(inherits)))
'''),
            ("policy.py", _LOOP, '''        granted = self.effective_permissions(user)
        denials = [p[1:] for p in granted if p.startswith("!")]
        if any(matches(pattern, permission) for pattern in denials):
            return False
        granted = {p for p in granted if not p.startswith("!")}
        owner = _owner_of(resource)
        for pattern in sorted(granted):
'''),
        ],
    },
    {
        "name": "alt-dfs-and-decision",
        "kind": "alternative",
        "intent": "Tentative graph with a colouring DFS; the policy computes a single decision over all patterns.",
        "edits": [
            ("roles.py", "from auth_errors import UnknownRole\n", "from auth_errors import RoleCycleError, UnknownRole\n"),
            ("roles.py", _EXTEND, '''        role = self.get(name)
        for parent in inherits:
            if parent not in self._roles:
                raise UnknownRole(parent)
        merged = tuple(dict.fromkeys(role.inherits + tuple(inherits)))
        graph = {key: value.inherits for key, value in self._roles.items()}
        graph[name] = merged
        state: dict[str, int] = {}

        def visit(node):
            state[node] = 1
            for nxt in graph[node]:
                if state.get(nxt) == 1:
                    raise RoleCycleError(f"cycle through {nxt}")
                if nxt not in state:
                    visit(nxt)
            state[node] = 2

        for node in sorted(graph):
            if node not in state:
                visit(node)
'''),
            ("policy.py", '''    def is_allowed(self, user, permission: str, resource=None) -> bool:
        if user.disabled:
            return False
''', '''    def is_allowed(self, user, permission: str, resource=None) -> bool:
        if user.disabled:
            return False
        decisions = {"deny" if p.startswith("!") and matches(p[1:], permission) else "other"
                     for p in self.effective_permissions(user)}
        if "deny" in decisions:
            return False
        return self._allowed_without_denials(user, permission, resource)

    def _allowed_without_denials(self, user, permission: str, resource=None) -> bool:
'''),
        ],
    },
    {
        "name": "partial-own-role-denies-only",
        "kind": "partial",
        "intent": "Only denials listed directly on the user's roles count. Violates: a denial applies at any inheritance level.",
        "edits": [
            ("roles.py", "from auth_errors import UnknownRole\n", "from auth_errors import RoleCycleError, UnknownRole\n"),
            ("roles.py", _EXTEND, '''        role = self.get(name)
        for parent in inherits:
            if parent not in self._roles:
                raise UnknownRole(parent)
            if parent == name or name in self.ancestors(parent):
                raise RoleCycleError(name)
        merged = tuple(dict.fromkeys(role.inherits + tuple(inherits)))
'''),
            ("policy.py", _LOOP, '''        granted = self.effective_permissions(user)
        direct = set()
        for name in user.roles:
            direct |= self._registry.get(name).permissions
        if any(p.startswith("!") and matches(p[1:], permission) for p in direct):
            return False
        owner = _owner_of(resource)
        for pattern in sorted(granted):
'''),
        ],
    },
    {
        "name": "partial-diamond-as-cycle",
        "kind": "partial",
        "intent": "Rejects any shared ancestor. Violates: diamond inheritance is not a cycle.",
        "edits": [
            ("roles.py", "from auth_errors import UnknownRole\n", "from auth_errors import RoleCycleError, UnknownRole\n"),
            ("roles.py", _EXTEND, '''        role = self.get(name)
        for parent in inherits:
            if parent not in self._roles:
                raise UnknownRole(parent)
        reachable = set(self.ancestors(name)) | {name}
        for parent in inherits:
            if reachable & ({parent} | set(self.ancestors(parent))):
                raise RoleCycleError(f"{name} -> {parent}")
        merged = tuple(dict.fromkeys(role.inherits + tuple(inherits)))
'''),
            ("policy.py", _LOOP, '''        granted = self.effective_permissions(user)
        if any(p.startswith("!") and matches(p[1:], permission) for p in granted):
            return False
        owner = _owner_of(resource)
        for pattern in sorted(granted):
'''),
        ],
    },
    {
        "name": "partial-exact-denies",
        "kind": "partial",
        "intent": "Denials compared as exact strings. Violates: the pattern after '!' follows policy.matches (wildcards).",
        "edits": [
            ("roles.py", "from auth_errors import UnknownRole\n", "from auth_errors import RoleCycleError, UnknownRole\n"),
            ("roles.py", _EXTEND, '''        role = self.get(name)
        for parent in inherits:
            if parent not in self._roles:
                raise UnknownRole(parent)
            if parent == name or name in self.ancestors(parent):
                raise RoleCycleError(name)
        merged = tuple(dict.fromkeys(role.inherits + tuple(inherits)))
'''),
            ("policy.py", _LOOP, '''        granted = self.effective_permissions(user)
        if "!" + permission in granted:
            return False
        owner = _owner_of(resource)
        for pattern in sorted(granted):
'''),
        ],
    },
]
