"""Exceptions raised by the configuration library."""


class ConfError(Exception):
    """Base class for every configuration error."""


class ParseError(ConfError):
    """A configuration text cannot be parsed."""

    def __init__(self, line: int, message: str):
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message


class SchemaError(ConfError):
    """A configuration does not satisfy its schema."""


class InterpolationError(ConfError):
    """A ``${...}`` reference cannot be resolved."""


class CoercionError(ConfError, ValueError):
    """A text value cannot be converted to the wanted kind."""
