"""Highlighting and snippets.

``highlight`` wraps every word of a text whose folded form is one of the given terms in
markers; ``snippet`` cuts a window of the text around the first highlighted word. Terms are
compared after ``textnorm.fold``.
"""

import re

from textnorm import collapse, fold

MARKERS = ("[", "]")


def _spans(text: str, terms) -> list[tuple[int, int]]:
    """Sorted, non-overlapping ``(start, end)`` spans of words matching ``terms``."""
    folded = fold(text)
    spans: set[tuple[int, int]] = set()
    for term in {fold(term) for term in terms if term}:
        pattern = r"(?<!\w)" + re.escape(term) + r"(?!\w)"
        spans.update(match.span() for match in re.finditer(pattern, folded))
    result: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if result and start < result[-1][1]:
            continue
        result.append((start, end))
    return result


def highlight(text: str, terms, markers=MARKERS) -> str:
    """``text`` with every matching word wrapped in ``markers``."""
    opening, closing = markers
    pieces: list[str] = []
    last = 0
    for start, end in _spans(text, terms):
        pieces.append(text[last:start])
        pieces.append(opening + text[start:end] + closing)
        last = end
    pieces.append(text[last:])
    return "".join(pieces)


def matched_terms(text: str, terms) -> list[str]:
    """The given terms that occur in ``text``, sorted."""
    wanted = {fold(term): term for term in terms if term}
    found = {fold(text[start:end]) for start, end in _spans(text, terms)}
    return sorted(wanted[key] for key in found if key in wanted)


def highlight_fields(doc, terms, fields, markers=MARKERS) -> dict[str, str]:
    """Highlighted text of each listed field that contains a match."""
    result = {}
    for name in fields:
        text = doc.get(name)
        if text and _spans(text, terms):
            result[name] = highlight(text, terms, markers)
    return result


def snippet(text: str, terms, width: int = 60, markers=MARKERS) -> str:
    """About ``width`` characters around the first match, highlighted; the start of the text
    when nothing matches. Cut ends are marked with ``...``."""
    text = collapse(text)
    spans = _spans(text, terms)
    if not spans:
        return text if len(text) <= width else text[:width].rstrip() + "..."
    first_start, first_end = spans[0]
    room = max(width - (first_end - first_start), 0)
    start = max(first_start - room // 2, 0)
    end = min(start + width, len(text))
    start = max(min(start, end - width), 0)
    while start > 0 and text[start - 1].isalnum() and start < first_start:
        start += 1
    while end < len(text) and text[end].isalnum() and end > first_end:
        end -= 1
    window = text[start:end].strip()
    marked = highlight(window, terms, markers)
    return ("..." if start > 0 else "") + marked + ("..." if end < len(text) else "")
