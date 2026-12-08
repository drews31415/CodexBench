"""Exceptions raised by the search library."""


class SearchError(Exception):
    """Base class for every search error."""


class QueryError(SearchError, ValueError):
    """A query cannot be parsed."""


class DocumentError(SearchError, KeyError):
    """A document id is unknown, duplicated or invalid."""

    def __str__(self) -> str:
        return str(self.args[0]) if self.args else ""
