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


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-single-pass-dfs',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): Policy.is_allowed makes one pass over all rules, ending at the first matching deny and only remembering a matching allow; RoleRegistry.extend runs a three-colour DFS over a trial copy of the whole inheritance graph and raises RoleCycleError before storing anything.',
        "edits": [
            ('policy.py',
             'OWN_SUFFIX = ":own"\n\n',
             'OWN_SUFFIX = ":own"\nDENY_PREFIX = "!"\n\n'),
            ('policy.py',
             '        owner = _owner_of(resource)\n        for pattern in sorted(granted):\n',
             '        owner = _owner_of(resource)\n        allowed = False\n        # One pass over every rule: a matching deny ends the decision at once, a matching\n        # allow is only remembered, because a deny found later still wins.\n        for pattern in sorted(granted):\n'),
            ('policy.py',
             '        for pattern in sorted(granted):\n            if pattern.endswith(OWN_SUFFIX):\n',
             '        for pattern in sorted(granted):\n            if pattern.startswith(DENY_PREFIX):\n                if matches(pattern[len(DENY_PREFIX):], permission):\n                    return False\n                continue\n            if allowed:\n                continue\n            if pattern.endswith(OWN_SUFFIX):\n'),
            ('policy.py',
             '                if owner is not None and owner == user.user_id and matches(base, permission):\n                    return True\n',
             '                allowed = owner is not None and owner == user.user_id and matches(base, permission)\n'),
            ('policy.py',
             '            if matches(pattern, permission):\n                return True\n        return False\n',
             '            allowed = matches(pattern, permission)\n        return allowed\n'),
            ('roles.py',
             'from auth_errors import UnknownRole\n',
             'from auth_errors import RoleCycleError, UnknownRole\n\n\ndef _find_cycle(graph: dict) -> list | None:\n    """A cycle in ``graph`` (name -> inherited names) as a list of names, or None.\n\n    Iterative three-colour depth-first search, started from every name in sorted order.\n    """\n    state: dict[str, int] = {}  # 1 = on the current path, 2 = finished\n    for start in sorted(graph):\n        if state.get(start):\n            continue\n        path = [start]\n        state[start] = 1\n        iterators = [iter(graph.get(start, ()))]\n        while iterators:\n            child = next(iterators[-1], None)\n            if child is None:\n                iterators.pop()\n                state[path.pop()] = 2\n                continue\n            if state.get(child) == 1:\n                return path[path.index(child):] + [child]\n            if not state.get(child):\n                state[child] = 1\n                path.append(child)\n                iterators.append(iter(graph.get(child, ())))\n    return None\n'),
            ('roles.py',
             '        merged = tuple(dict.fromkeys(role.inherits + tuple(inherits)))\n        updated = Role(role.name, role.permissions, merged)\n',
             '        merged = tuple(dict.fromkeys(role.inherits + tuple(inherits)))\n        trial = {other: existing.inherits for other, existing in self._roles.items()}\n        trial[name] = merged\n        cycle = _find_cycle(trial)\n        if cycle is not None:\n            raise RoleCycleError(" -> ".join(cycle))\n        updated = Role(role.name, role.permissions, merged)\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
