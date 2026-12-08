"""Exception types shared by every module of the authentication library."""


class AuthError(Exception):
    """Base class for all errors raised by this library."""


class InvalidUsername(AuthError):
    """The username is empty, too short, too long or uses characters outside the allowed set."""


class DuplicateUser(AuthError):
    """Another account already uses the same normalized username."""


class UnknownUser(AuthError):
    """No account matches the given username or user id."""


class InvalidCredentials(AuthError):
    """The username/password pair was not accepted."""


class AccountLocked(AuthError):
    """Too many failed logins; the account is temporarily locked."""


class AccountDisabled(AuthError):
    """The account was disabled by an administrator."""


class TokenError(AuthError):
    """Base class for token problems."""


class TokenInvalid(TokenError):
    """The token is malformed, has a bad signature or names an unknown subject."""


class TokenExpired(TokenError):
    """The token's expiry time has passed."""


class TokenRevoked(TokenError):
    """The token was valid once but has been revoked."""


class PermissionDenied(AuthError):
    """The user may not perform the requested action."""


class UnknownRole(AuthError):
    """A role name was used before it was defined."""


class RoleCycleError(AuthError):
    """Role inheritance would contain a cycle."""


class ApiKeyError(AuthError):
    """An API key is malformed, unknown or revoked."""
