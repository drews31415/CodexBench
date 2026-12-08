"""Exception types shared by the ingestion modules."""


class IngestError(Exception):
    """Base class for every error raised by this package."""


class ParseError(IngestError):
    """The CSV text cannot be split into rows."""

    def __init__(self, line: int, message: str):
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message


class SchemaError(IngestError):
    """The header does not fit the schema (missing or repeated columns)."""


class FieldError(ValueError):
    """A single value cannot be converted to its field type."""


class SinkError(IngestError):
    """The sink refused a batch."""
