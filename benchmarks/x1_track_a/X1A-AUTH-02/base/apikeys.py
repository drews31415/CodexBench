"""Long-lived API keys for service accounts.

A key is shown once as ``ak_<prefix>_<secret>``: ``prefix`` is 8 lowercase hex characters
used for lookup, ``secret`` is base64url text. Only the SHA-256 of the secret is stored.
"""

from dataclasses import dataclass, field

from auth_errors import ApiKeyError
from encoding import b64url_encode, constant_time_equal, sha256_hex


@dataclass
class ApiKey:
    prefix: str
    user_id: str
    label: str
    secret_sha256: str
    scopes: tuple = ()
    created_at: int = 0
    last_used_at: int | None = None
    revoked: bool = False
    uses: list = field(default_factory=list)


class ApiKeyStore:
    def __init__(self, clock, random_source):
        self._clock = clock
        self._random = random_source
        self._keys: dict[str, ApiKey] = {}

    def create(self, user_id: str, label: str, scopes=()) -> str:
        """Create a key and return its plaintext. The plaintext is not stored."""
        prefix = self._random.token_hex(4)
        while prefix in self._keys:
            prefix = self._random.token_hex(4)
        secret = b64url_encode(self._random.token_bytes(24))
        self._keys[prefix] = ApiKey(prefix, user_id, label, sha256_hex(secret.encode("ascii")),
                                    tuple(sorted(set(scopes))), self._clock.now())
        return f"ak_{prefix}_{secret}"

    @staticmethod
    def parse(plaintext: str) -> tuple[str, str]:
        if not isinstance(plaintext, str) or not plaintext.startswith("ak_"):
            raise ApiKeyError("not an API key")
        prefix, sep, secret = plaintext[3:].partition("_")
        if not sep or len(prefix) != 8 or not secret:
            raise ApiKeyError("malformed API key")
        return prefix, secret

    def authenticate(self, plaintext: str) -> ApiKey:
        prefix, secret = self.parse(plaintext)
        key = self._keys.get(prefix)
        if key is None or not constant_time_equal(sha256_hex(secret.encode("ascii")), key.secret_sha256):
            raise ApiKeyError("unknown API key")
        if key.revoked:
            raise ApiKeyError("revoked API key")
        key.last_used_at = self._clock.now()
        key.uses.append(key.last_used_at)
        return key

    def revoke(self, prefix: str) -> None:
        try:
            self._keys[prefix].revoked = True
        except KeyError:
            raise ApiKeyError("unknown API key prefix") from None

    def keys_for(self, user_id: str) -> list[ApiKey]:
        return sorted((k for k in self._keys.values() if k.user_id == user_id), key=lambda k: k.created_at)
