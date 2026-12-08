"""Login, logout and token authentication.

``SessionManager`` ties the user store, the password hasher, the token service and the
audit log together. Audit event names used here: ``login``, ``login_failed``,
``account_locked``, ``logout``, ``password_changed``.
"""

from auth_errors import (AccountDisabled, AccountLocked, InvalidCredentials, PermissionDenied, TokenInvalid,
                         TokenRevoked, UnknownUser)
from policy import matches


class SessionManager:
    def __init__(self, users, hasher, tokens, audit, clock, max_failures: int = 5, lockout_seconds: int = 300):
        self.users = users
        self.hasher = hasher
        self.tokens = tokens
        self.audit = audit
        self._clock = clock
        self.max_failures = max_failures
        self.lockout_seconds = lockout_seconds
        self._revoked: set[str] = set()

    def login(self, username: str, password: str, scopes=()) -> str:
        """Check the password and return a new token. Failed attempts count toward lockout."""
        user = self.users.find(username)
        if user is None:
            self.audit.record("login_failed", username, reason="unknown_user")
            raise InvalidCredentials(username)
        if user.disabled:
            self.audit.record("login_failed", user.username, reason="disabled")
            raise AccountDisabled(user.username)
        if self.users.is_locked(user.user_id):
            self.audit.record("login_failed", user.username, reason="locked")
            raise AccountLocked(user.username)
        if not self.hasher.verify(password, user.password_hash):
            locked = self.users.record_failure(user.user_id, self.max_failures, self.lockout_seconds)
            self.audit.record("login_failed", user.username, reason="bad_password")
            if locked:
                self.audit.record("account_locked", user.username, until=user.locked_until)
            raise InvalidCredentials(username)
        self.users.reset_failures(user.user_id)
        token = self.tokens.issue(user, scopes)
        self.audit.record("login", user.username, scopes=sorted(set(scopes)))
        return token

    def _claims(self, token: str) -> dict:
        claims = self.tokens.verify(token)
        if claims["jti"] in self._revoked:
            raise TokenRevoked(claims["jti"])
        return claims

    def authenticate(self, token: str):
        """Return the user a valid token belongs to."""
        claims = self._claims(token)
        try:
            user = self.users.get_by_id(claims["sub"])
        except UnknownUser:
            raise TokenInvalid("unknown subject") from None
        if user.disabled:
            raise TokenRevoked(claims["jti"])
        if user.tokens_valid_after is not None and claims["iat"] < user.tokens_valid_after:
            raise TokenRevoked(claims["jti"])
        return user

    def logout(self, token: str) -> None:
        claims = self._claims(token)
        self._revoked.add(claims["jti"])
        user = self.users.get_by_id(claims["sub"])
        self.audit.record("logout", user.username)

    def change_password(self, username: str, old_password: str, new_password: str) -> None:
        """Replace the password after checking the old one. Revokes earlier tokens."""
        user = self.users.get(username)
        if not self.hasher.verify(old_password, user.password_hash):
            self.audit.record("login_failed", user.username, reason="bad_password")
            raise InvalidCredentials(username)
        self.users.set_password_hash(user.user_id, self.hasher.hash(new_password))
        self.audit.record("password_changed", user.username)

    def require(self, token: str, permission: str, policy, resource=None):
        """Authenticate, check the token scopes, then the user's permissions."""
        user = self.authenticate(token)
        scopes = self.tokens.verify(token)["scopes"]
        if scopes and not any(matches(scope, permission) for scope in scopes):
            raise PermissionDenied(f"token scope does not cover {permission}")
        policy.authorize(user, permission, resource)
        return user
