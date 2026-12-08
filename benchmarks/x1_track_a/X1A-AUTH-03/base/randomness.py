"""Deterministic byte source used for salts, token ids and API key secrets.

Production code would use ``os.urandom``; this library takes any object with a
``token_bytes(n)`` method so tests can reproduce every generated value.
"""

import hashlib


class SequenceRandom:
    """Expands a seed with SHA-256 in counter mode. Not for cryptographic use."""

    def __init__(self, seed: bytes = b"aah-auth"):
        if not isinstance(seed, bytes):
            raise TypeError("seed must be bytes")
        self._seed = seed
        self._counter = 0

    def token_bytes(self, n: int) -> bytes:
        if not isinstance(n, int) or n <= 0:
            raise ValueError("n must be a positive integer")
        out = bytearray()
        while len(out) < n:
            self._counter += 1
            block = hashlib.sha256(self._seed + self._counter.to_bytes(8, "big")).digest()
            out.extend(block)
        return bytes(out[:n])

    def token_hex(self, n: int) -> str:
        return self.token_bytes(n).hex()

    @property
    def draws(self) -> int:
        """How many SHA-256 blocks have been produced so far."""
        return self._counter
