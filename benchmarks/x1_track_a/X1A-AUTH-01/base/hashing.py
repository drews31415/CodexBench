"""Password hashing with PBKDF2.

Stored format: ``<algorithm>$<iterations>$<salt b64url>$<digest b64url>``.
The current algorithm is ``pbkdf2_sha256``. Iteration counts are kept small in this
library so that tests stay fast; deployments configure a larger value.
"""

import hashlib

from encoding import b64url_decode, b64url_encode, constant_time_equal

ALGORITHM = "pbkdf2_sha256"
DEFAULT_ITERATIONS = 1200
SALT_BYTES = 16
_DIGESTS = {"pbkdf2_sha256": "sha256"}


def parse_hash(encoded: str) -> tuple[str, int, bytes, bytes]:
    """Split a stored hash into ``(algorithm, iterations, salt, digest)``.

    Raise ``ValueError`` when the text does not have four ``$``-separated fields or the
    iteration count is not a positive integer.
    """
    if not isinstance(encoded, str):
        raise ValueError("stored hash must be a string")
    fields = encoded.split("$")
    if len(fields) != 4:
        raise ValueError("stored hash must have four fields")
    algorithm, iterations, salt, digest = fields
    if not iterations.isdigit() or int(iterations) <= 0:
        raise ValueError("iteration count must be a positive integer")
    return algorithm, int(iterations), b64url_decode(salt), b64url_decode(digest)


def format_hash(algorithm: str, iterations: int, salt: bytes, digest: bytes) -> str:
    return f"{algorithm}${iterations}${b64url_encode(salt)}${b64url_encode(digest)}"


def _derive(algorithm: str, password: str, salt: bytes, iterations: int) -> bytes:
    try:
        name = _DIGESTS[algorithm]
    except KeyError:
        raise ValueError(f"unsupported hash algorithm: {algorithm}") from None
    return hashlib.pbkdf2_hmac(name, password.encode("utf-8"), salt, iterations)


class PasswordHasher:
    """Hashes new passwords with the configured policy and verifies stored hashes."""

    def __init__(self, random_source, iterations: int = DEFAULT_ITERATIONS):
        if not isinstance(iterations, int) or iterations <= 0:
            raise ValueError("iterations must be a positive integer")
        self._random = random_source
        self.iterations = iterations

    def hash(self, password: str) -> str:
        if not isinstance(password, str) or not password:
            raise ValueError("password must be a non-empty string")
        salt = self._random.token_bytes(SALT_BYTES)
        digest = _derive(ALGORITHM, password, salt, self.iterations)
        return format_hash(ALGORITHM, self.iterations, salt, digest)

    def verify(self, password: str, encoded: str) -> bool:
        """True when ``password`` matches ``encoded``.

        A malformed stored hash or an unsupported algorithm raises ``ValueError``; a wrong
        password returns False.
        """
        algorithm, iterations, salt, digest = parse_hash(encoded)
        if not isinstance(password, str):
            return False
        candidate = _derive(algorithm, password, salt, iterations)
        return constant_time_equal(candidate, digest)

    def needs_rehash(self, encoded: str) -> bool:
        """Whether ``encoded`` differs from the current hashing policy."""
        algorithm, iterations, _, _ = parse_hash(encoded)
        return algorithm != ALGORITHM or iterations != self.iterations
