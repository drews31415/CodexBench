"""Signed bearer tokens.

A token is ``<header>.<claims>.<signature>``: base64url canonical JSON header and claims,
then base64url HMAC-SHA256 of ``<header>.<claims>`` under the service secret.

Claims always present: ``sub`` (user id), ``iat`` (issue time), ``exp`` (expiry time),
``jti`` (unique token id) and ``scopes`` (sorted list of scope patterns).
"""

from auth_errors import TokenExpired, TokenInvalid
from encoding import (b64url_decode, b64url_encode, canonical_json, constant_time_equal, hmac_sha256,
                      parse_json_object, split_compact)

HEADER = {"alg": "HS256", "typ": "AAT"}
REQUIRED_CLAIMS = ("sub", "iat", "exp", "jti", "scopes")


class TokenService:
    def __init__(self, secret: bytes, clock, random_source, ttl_seconds: int = 3600):
        if not isinstance(secret, bytes) or len(secret) < 16:
            raise ValueError("secret must be at least 16 bytes")
        if not isinstance(ttl_seconds, int) or ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be a positive integer")
        self._secret = secret
        self._clock = clock
        self._random = random_source
        self.ttl_seconds = ttl_seconds

    def _sign(self, signing_input: str) -> str:
        return b64url_encode(hmac_sha256(self._secret, signing_input.encode("ascii")))

    def issue(self, user, scopes=()) -> str:
        """Issue a token for ``user`` (any object with ``user_id``)."""
        now = self._clock.now()
        claims = {
            "sub": user.user_id,
            "iat": now,
            "exp": now + self.ttl_seconds,
            "jti": b64url_encode(self._random.token_bytes(9)),
            "scopes": sorted(set(scopes)),
        }
        signing_input = b64url_encode(canonical_json(HEADER)) + "." + b64url_encode(canonical_json(claims))
        return signing_input + "." + self._sign(signing_input)

    def decode_unverified(self, token: str) -> dict:
        """Claims without checking the signature or expiry. For diagnostics only."""
        try:
            _, claims, _ = split_compact(token, 3)
            return parse_json_object(b64url_decode(claims))
        except ValueError as exc:
            raise TokenInvalid(str(exc)) from None

    def verify(self, token: str) -> dict:
        """Return the claims of a well-formed, correctly signed, unexpired token."""
        try:
            header, claims, signature = split_compact(token, 3)
            if parse_json_object(b64url_decode(header)) != HEADER:
                raise ValueError("unexpected header")
            if not constant_time_equal(self._sign(header + "." + claims), signature):
                raise ValueError("bad signature")
            data = parse_json_object(b64url_decode(claims))
        except ValueError as exc:
            raise TokenInvalid(str(exc)) from None
        if any(name not in data for name in REQUIRED_CLAIMS):
            raise TokenInvalid("missing claims")
        if not isinstance(data["exp"], int) or not isinstance(data["iat"], int):
            raise TokenInvalid("bad time claims")
        if self._clock.now() >= data["exp"]:
            raise TokenExpired(data["jti"])
        return data
