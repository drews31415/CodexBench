"""Authorization decisions.

``matches(pattern, permission)`` is the single matching rule, shared with token scope checks
in ``sessions``:

* an exact string matches itself;
* ``prefix:*`` matches any permission that starts with ``prefix:`` and has at least one more
  segment (``doc:*`` matches ``doc:read`` and ``doc:page:read`` but not ``doc`` or ``docs:read``);
* ``*`` alone matches everything.

A permission granted with the ``:own`` suffix (``doc:edit:own``) allows ``doc:edit`` only
on resources whose ``owner_id`` equals the user's id.
"""

from auth_errors import PermissionDenied

OWN_SUFFIX = ":own"


def matches(pattern: str, permission: str) -> bool:
    if pattern == "*":
        return True
    if pattern.endswith(":*"):
        prefix = pattern[:-1]
        return permission.startswith(prefix) and len(permission) > len(prefix)
    return pattern == permission


def _owner_of(resource):
    if resource is None:
        return None
    if isinstance(resource, dict):
        return resource.get("owner_id")
    return getattr(resource, "owner_id", None)


class Policy:
    def __init__(self, registry):
        self._registry = registry

    def effective_permissions(self, user) -> frozenset:
        return self._registry.permissions_for(user.roles)

    def is_allowed(self, user, permission: str, resource=None) -> bool:
        if user.disabled:
            return False
        granted = self.effective_permissions(user)
        owner = _owner_of(resource)
        for pattern in sorted(granted):
            if pattern.endswith(OWN_SUFFIX):
                base = pattern[: -len(OWN_SUFFIX)]
                if owner is not None and owner == user.user_id and matches(base, permission):
                    return True
                continue
            if matches(pattern, permission):
                return True
        return False

    def authorize(self, user, permission: str, resource=None) -> None:
        if not self.is_allowed(user, permission, resource):
            raise PermissionDenied(f"{user.username} may not {permission}")
