"""Load a persisted dashboard layout."""

from layout_schema import parse_current


def load_layout(document):
    return parse_current(document)
