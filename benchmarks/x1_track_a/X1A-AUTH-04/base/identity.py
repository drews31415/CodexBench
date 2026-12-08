"""Username and e-mail normalization.

A user registers with a *display* username (kept as typed, without surrounding spaces).
All lookups, duplicate checks and lockout bookkeeping use the *normalized* username.
"""

import re

from auth_errors import InvalidUsername

MIN_LENGTH = 3
MAX_LENGTH = 32
_ALLOWED = re.compile(r"[a-z0-9._-]+")


def fold(text: str) -> str:
    """Shared case folding for usernames and e-mail domains: strip spaces and lower-case."""
    return text.strip().lower()


def normalize_username(name: str) -> str:
    """Return the lookup key for ``name``. Does not validate."""
    if not isinstance(name, str):
        raise InvalidUsername("username must be a string")
    return fold(name)


def validate_username(name: str) -> str:
    """Return the normalized username, or raise ``InvalidUsername``.

    The length limits and the allowed characters (``a-z``, ``0-9``, ``.``, ``_``, ``-``)
    apply to the normalized form.
    """
    normalized = normalize_username(name)
    if not MIN_LENGTH <= len(normalized) <= MAX_LENGTH:
        raise InvalidUsername(f"username must be {MIN_LENGTH}-{MAX_LENGTH} characters")
    if not _ALLOWED.fullmatch(normalized):
        raise InvalidUsername("username may only use a-z, 0-9, '.', '_' and '-'")
    return normalized


def display_username(name: str) -> str:
    """The form shown to people: the registered text without surrounding spaces."""
    if not isinstance(name, str):
        raise InvalidUsername("username must be a string")
    return name.strip()


def normalize_email(address: str) -> str:
    """Keep the local part as written; fold the domain. Raise ``ValueError`` if malformed."""
    if not isinstance(address, str):
        raise ValueError("e-mail must be a string")
    local, sep, domain = address.strip().rpartition("@")
    if not sep or not local or not domain or "@" in local or " " in address.strip():
        raise ValueError("malformed e-mail address")
    return f"{local}@{fold(domain)}"
