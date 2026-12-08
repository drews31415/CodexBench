"""Suggestions from the index vocabulary: completion and spelling correction."""

from textnorm import fold


def complete(index, prefix: str, limit: int = 5, field: str | None = None) -> list[str]:
    """Vocabulary terms starting with the folded ``prefix``, most frequent first, then by term."""
    start = fold(prefix.strip())
    if not start:
        return []
    candidates = [term for term in index.vocabulary(field) if term.startswith(start)]
    return sorted(candidates, key=lambda term: (-index.doc_frequency(term), term))[:limit]


def edit_distance(first: str, second: str) -> int:
    """Levenshtein distance."""
    previous = list(range(len(second) + 1))
    for row, a in enumerate(first, start=1):
        current = [row]
        for column, b in enumerate(second, start=1):
            current.append(min(previous[column] + 1, current[column - 1] + 1,
                               previous[column - 1] + (a != b)))
        previous = current
    return previous[-1]


def did_you_mean(index, word: str, max_distance: int = 2) -> str | None:
    """The closest vocabulary term within ``max_distance`` edits, or ``None`` when ``word``
    is itself a term. Ties go to the more frequent term, then to the smaller term."""
    target = fold(word.strip())
    vocabulary = index.vocabulary()
    if not target or target in vocabulary:
        return None
    best = None
    for term in vocabulary:
        if abs(len(term) - len(target)) > max_distance:
            continue
        distance = edit_distance(target, term)
        if distance > max_distance:
            continue
        key = (distance, -index.doc_frequency(term), term)
        if best is None or key < best[0]:
            best = (key, term)
    return best[1] if best else None


def related_terms(index, term: str, limit: int = 5) -> list[tuple[str, int]]:
    """Terms that share documents with ``term``: ``(term, shared documents)``, most shared first."""
    target = fold(term)
    docs = set()
    for name in index.fields:
        plist = index.postings[name].get(target)
        if plist is not None:
            docs.update(plist.docs())
    counts: dict[str, int] = {}
    for other in index.vocabulary():
        if other == target:
            continue
        shared = set()
        for name in index.fields:
            plist = index.postings[name].get(other)
            if plist is not None:
                shared.update(doc for doc in plist.docs() if doc in docs)
        if shared:
            counts[other] = len(shared)
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
