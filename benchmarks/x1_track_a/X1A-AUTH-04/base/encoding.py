"""Shared encoding helpers: base64url without padding, canonical JSON and HMAC.

Used by ``tokens``, ``hashing`` and ``apikeys``. Changing the output of any helper here
changes the bytes of every token, password hash and API key the library produces.
"""

import base64
import binascii
import hashlib
import hmac
import json
import string

_B64URL_ALPHABET = frozenset(string.ascii_letters + string.digits + "-_")


def b64url_encode(data: bytes) -> str:
    """Encode bytes as base64url and strip the ``=`` padding."""
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("expected bytes")
    return base64.urlsafe_b64encode(bytes(data)).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    """Decode unpadded base64url. Raise ``ValueError`` for anything else."""
    if not isinstance(text, str) or not text:
        raise ValueError("empty base64url segment")
    if any(ch not in _B64URL_ALPHABET for ch in text):
        raise ValueError("invalid base64url character")
    if len(text) % 4 == 1:
        raise ValueError("invalid base64url length")
    padded = text + "=" * (-len(text) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except (binascii.Error, ValueError) as exc:
        raise ValueError("invalid base64url segment") from exc


def canonical_json(value) -> bytes:
    """Deterministic UTF-8 JSON: sorted keys, no insignificant whitespace."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def parse_json_object(data: bytes) -> dict:
    """Parse UTF-8 JSON that must be an object. Raise ``ValueError`` otherwise."""
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def hmac_sha256(key: bytes, message: bytes) -> bytes:
    return hmac.new(key, message, hashlib.sha256).digest()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def constant_time_equal(a, b) -> bool:
    """Compare two str or bytes values without early exit."""
    if isinstance(a, str):
        a = a.encode("utf-8")
    if isinstance(b, str):
        b = b.encode("utf-8")
    return hmac.compare_digest(a, b)


def split_compact(token: str, parts: int) -> list[str]:
    """Split a dot-separated compact value into exactly ``parts`` non-empty segments."""
    if not isinstance(token, str):
        raise ValueError("token must be a string")
    segments = token.split(".")
    if len(segments) != parts or any(not segment for segment in segments):
        raise ValueError(f"expected {parts} dot-separated segments")
    return segments
