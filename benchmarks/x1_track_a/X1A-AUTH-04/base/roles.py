"""Role definitions and inheritance.

A role has a set of permission strings and may inherit other roles. A role's expanded
permission set is its own permissions plus those of every role it inherits, directly or
indirectly. Permission strings look like ``resource:action`` and may end in ``*``
(``doc:*``) or carry an ``:own`` suffix (``doc:edit:own``); see ``policy`` for matching.
"""

from dataclasses import dataclass

from auth_errors import UnknownRole


@dataclass(frozen=True)
class Role:
    name: str
    permissions: frozenset
    inherits: tuple


class RoleRegistry:
    def __init__(self):
        self._roles: dict[str, Role] = {}

    def define(self, name: str, permissions=(), inherits=()) -> Role:
        """Define a new role. Every inherited role must already exist."""
        if not isinstance(name, str) or not name:
            raise ValueError("role name must be a non-empty string")
        if name in self._roles:
            raise ValueError(f"role already defined: {name}")
        for parent in inherits:
            if parent not in self._roles:
                raise UnknownRole(parent)
        role = Role(name, frozenset(permissions), tuple(dict.fromkeys(inherits)))
        self._roles[name] = role
        return role

    def extend(self, name: str, inherits) -> Role:
        """Add more inherited roles to an existing role."""
        role = self.get(name)
        for parent in inherits:
            if parent not in self._roles:
                raise UnknownRole(parent)
        merged = tuple(dict.fromkeys(role.inherits + tuple(inherits)))
        updated = Role(role.name, role.permissions, merged)
        self._roles[name] = updated
        return updated

    def grant(self, name: str, permissions) -> Role:
        """Add permissions to an existing role."""
        role = self.get(name)
        updated = Role(role.name, role.permissions | frozenset(permissions), role.inherits)
        self._roles[name] = updated
        return updated

    def get(self, name: str) -> Role:
        try:
            return self._roles[name]
        except KeyError:
            raise UnknownRole(name) from None

    def names(self) -> list[str]:
        return sorted(self._roles)

    def ancestors(self, name: str) -> list[str]:
        """Every role ``name`` inherits from, directly or indirectly, in sorted order."""
        seen: set[str] = set()
        stack = list(self.get(name).inherits)
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(self.get(current).inherits)
        return sorted(seen)

    def expand(self, name: str) -> frozenset:
        """The role's own permissions plus all inherited permissions."""
        role = self.get(name)
        permissions = set(role.permissions)
        for parent in role.inherits:
            permissions |= self.expand(parent)
        return frozenset(permissions)

    def permissions_for(self, roles) -> frozenset:
        """Union of the expanded permissions of every listed role. Unknown roles raise."""
        result: set[str] = set()
        for name in sorted(set(roles)):
            result |= self.expand(name)
        return frozenset(result)
