"""One object that wires every component of the library together.

Applications (and the checks of this repository) usually start from ``AuthService``.
Audit event names added here: ``user_created``, ``role_granted``, ``role_revoked``,
``roles_replaced``, ``user_disabled``, ``api_key_created``, ``api_key_revoked``.
"""

from apikeys import ApiKeyStore
from audit import AuditLog
from auth_errors import ApiKeyError, PermissionDenied, TokenError
from clock import ManualClock
from hashing import DEFAULT_ITERATIONS, PasswordHasher
from policy import Policy, matches
from randomness import SequenceRandom
from roles import RoleRegistry
from sessions import SessionManager
from tokens import TokenService
from users import UserStore

DEFAULT_SECRET = b"aah-auth-test-secret-0123456789"


class AuthService:
    def __init__(self, *, secret: bytes = DEFAULT_SECRET, start: int = 1_700_000_000,
                 iterations: int = DEFAULT_ITERATIONS, ttl_seconds: int = 3600, max_failures: int = 5,
                 lockout_seconds: int = 300, seed: bytes = b"aah-auth"):
        self.clock = ManualClock(start)
        self.random = SequenceRandom(seed)
        self.audit = AuditLog(self.clock)
        self.users = UserStore(self.clock)
        self.hasher = PasswordHasher(self.random, iterations)
        self.tokens = TokenService(secret, self.clock, self.random, ttl_seconds)
        self.sessions = SessionManager(self.users, self.hasher, self.tokens, self.audit, self.clock,
                                       max_failures, lockout_seconds)
        self.roles = RoleRegistry()
        self.policy = Policy(self.roles)
        self.apikeys = ApiKeyStore(self.clock, self.random)

    # -- accounts ------------------------------------------------------------------------

    def register(self, username: str, password: str, roles=(), email: str | None = None):
        for role in roles:
            self.roles.get(role)
        user = self.users.create_user(username, self.hasher.hash(password), roles, email)
        self.audit.record("user_created", user.username)
        return user

    def grant_role(self, username: str, role: str) -> None:
        self.roles.get(role)
        user = self.users.get(username)
        self.users.add_role(user.user_id, role)
        self.audit.record("role_granted", user.username, role=role)

    def revoke_role(self, username: str, role: str) -> None:
        user = self.users.get(username)
        self.users.remove_role(user.user_id, role)
        self.audit.record("role_revoked", user.username, role=role)

    def replace_roles(self, username: str, roles) -> None:
        for role in roles:
            self.roles.get(role)
        user = self.users.get(username)
        self.users.set_roles(user.user_id, roles)
        self.audit.record("roles_replaced", user.username, roles=sorted(set(roles)))

    def disable_user(self, username: str) -> None:
        user = self.users.get(username)
        self.users.disable(user.user_id)
        self.audit.record("user_disabled", user.username)

    # -- tokens --------------------------------------------------------------------------

    def login(self, username: str, password: str, scopes=()) -> str:
        return self.sessions.login(username, password, scopes)

    def can(self, token: str, permission: str, resource=None) -> bool:
        """True when ``token`` is valid and allows ``permission`` on ``resource``."""
        try:
            self.sessions.require(token, permission, self.policy, resource)
        except (PermissionDenied, TokenError):
            return False
        return True

    # -- API keys ------------------------------------------------------------------------

    def create_api_key(self, username: str, label: str, scopes=()) -> str:
        user = self.users.get(username)
        plaintext = self.apikeys.create(user.user_id, label, scopes)
        self.audit.record("api_key_created", user.username, label=label)
        return plaintext

    def revoke_api_key(self, plaintext: str) -> None:
        prefix, _ = self.apikeys.parse(plaintext)
        key = self.apikeys.authenticate(plaintext)
        self.apikeys.revoke(prefix)
        self.audit.record("api_key_revoked", self.users.get_by_id(key.user_id).username, label=key.label)

    def authenticate_api_key(self, plaintext: str):
        key = self.apikeys.authenticate(plaintext)
        user = self.users.get_by_id(key.user_id)
        if user.disabled:
            raise ApiKeyError("owner account is disabled")
        return user

    def api_key_allows(self, plaintext: str, permission: str, resource=None) -> bool:
        try:
            key = self.apikeys.authenticate(plaintext)
            user = self.authenticate_api_key(plaintext)
        except ApiKeyError:
            return False
        if key.scopes and not any(matches(scope, permission) for scope in key.scopes):
            return False
        return self.policy.is_allowed(user, permission, resource)

    # -- reporting -----------------------------------------------------------------------

    def user_report(self, username: str) -> dict:
        user = self.users.get(username)
        return {
            "user_id": user.user_id,
            "username": user.username,
            "roles": sorted(user.roles),
            "permissions": sorted(self.policy.effective_permissions(user)),
            "locked": self.users.is_locked(user.user_id),
            "disabled": user.disabled,
            "api_keys": len(self.apikeys.keys_for(user.user_id)),
            "events": len(self.audit.for_user(user.username)),
        }
