"""In-memory user accounts.

Accounts are looked up by normalized username (see ``identity``). The store keeps the
failed-login counter, the lockout deadline and the token cut-off time used by sessions.
"""

from dataclasses import dataclass, field

from auth_errors import DuplicateUser, UnknownUser
from identity import display_username, normalize_email, normalize_username, validate_username


@dataclass
class User:
    user_id: str
    username: str
    normalized: str
    password_hash: str
    roles: set = field(default_factory=set)
    email: str | None = None
    failed_attempts: int = 0
    locked_until: int | None = None
    tokens_valid_after: int | None = None
    disabled: bool = False


class UserStore:
    def __init__(self, clock):
        self._clock = clock
        self._by_id: dict[str, User] = {}
        self._by_name: dict[str, str] = {}
        self._next_id = 1

    # -- creation and lookup -------------------------------------------------------------

    def create_user(self, username: str, password_hash: str, roles=(), email: str | None = None) -> User:
        normalized = validate_username(username)
        if normalized in self._by_name:
            raise DuplicateUser(normalized)
        user_id = f"u{self._next_id:04d}"
        self._next_id += 1
        user = User(user_id=user_id, username=display_username(username), normalized=normalized,
                    password_hash=password_hash, roles=set(roles),
                    email=normalize_email(email) if email is not None else None)
        self._by_id[user_id] = user
        self._by_name[normalized] = user_id
        return user

    def find(self, username: str) -> User | None:
        """The user for ``username``, or None. Never raises for unknown names."""
        if not isinstance(username, str):
            return None
        user_id = self._by_name.get(normalize_username(username))
        return self._by_id.get(user_id) if user_id is not None else None

    def get(self, username: str) -> User:
        user = self.find(username)
        if user is None:
            raise UnknownUser(username)
        return user

    def get_by_id(self, user_id: str) -> User:
        try:
            return self._by_id[user_id]
        except KeyError:
            raise UnknownUser(user_id) from None

    def all_users(self) -> list[User]:
        return [self._by_id[key] for key in sorted(self._by_id)]

    # -- roles ---------------------------------------------------------------------------

    def set_roles(self, user_id: str, roles) -> None:
        user = self.get_by_id(user_id)
        user.roles = set(roles)

    def add_role(self, user_id: str, role: str) -> None:
        user = self.get_by_id(user_id)
        user.roles.add(role)

    def remove_role(self, user_id: str, role: str) -> None:
        user = self.get_by_id(user_id)
        user.roles.discard(role)

    # -- credentials and lockout ---------------------------------------------------------

    def set_password_hash(self, user_id: str, encoded: str) -> None:
        """Store a new password hash and revoke tokens issued before now."""
        user = self.get_by_id(user_id)
        user.password_hash = encoded
        user.tokens_valid_after = self._clock.now()

    def record_failure(self, user_id: str, max_failures: int, lockout_seconds: int) -> bool:
        """Count a failed login; lock the account when the limit is reached. Return locked?"""
        user = self.get_by_id(user_id)
        user.failed_attempts += 1
        if user.failed_attempts >= max_failures:
            user.locked_until = self._clock.now() + lockout_seconds
            user.failed_attempts = 0
            return True
        return False

    def reset_failures(self, user_id: str) -> None:
        user = self.get_by_id(user_id)
        user.failed_attempts = 0
        user.locked_until = None

    def is_locked(self, user_id: str) -> bool:
        user = self.get_by_id(user_id)
        return user.locked_until is not None and self._clock.now() < user.locked_until

    def disable(self, user_id: str) -> None:
        self.get_by_id(user_id).disabled = True

    def enable(self, user_id: str) -> None:
        self.get_by_id(user_id).disabled = False
