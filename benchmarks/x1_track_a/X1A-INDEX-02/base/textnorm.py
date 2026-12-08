"""Text normalization shared by indexing, querying, suggestions and highlighting.

``fold`` turns a word into the form stored in the index: lowercased. Every place that
compares words (the tokenizer, the query parser, completion and highlighting) goes through
``fold`` so that they agree.
"""

import re

WORD = re.compile(r"\w+")


def fold(text: str) -> str:
    """The comparison form of a word or text."""
    return text.lower()


def word_spans(text: str) -> list[tuple[int, int]]:
    """``(start, end)`` offsets of every word in ``text``."""
    return [match.span() for match in WORD.finditer(text)]


def collapse(text: str) -> str:
    """Runs of whitespace become one space; leading and trailing whitespace is dropped."""
    return " ".join(text.split())


def shorten(text: str, width: int, ellipsis: str = "...") -> str:
    """``text`` cut to at most ``width`` characters, ending in ``ellipsis`` when cut."""
    if len(text) <= width:
        return text
    if width <= len(ellipsis):
        return ellipsis[:width]
    return text[:width - len(ellipsis)].rstrip() + ellipsis
