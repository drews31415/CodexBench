"""Corpus analysis on top of the index: top terms, tf-idf vectors and similar documents."""

import math

from scoring import idf


def top_terms(index, field: str, limit: int = 10) -> list[tuple[str, int]]:
    """``(term, document frequency)`` of one field, most frequent first, then by term."""
    postings = index.postings[field]
    pairs = [(term, postings.df(term)) for term in postings.terms()]
    return sorted(pairs, key=lambda pair: (-pair[1], pair[0]))[:limit]


def term_vector(index, doc_id: str, field: str) -> dict[str, float]:
    """tf-idf weights of the terms of one field of one document, by term."""
    postings = index.postings[field]
    vector = {}
    for term in postings.terms():
        tf = postings.tf(term, doc_id)
        if tf:
            vector[term] = tf * idf(index.doc_count, postings.df(term))
    return dict(sorted(vector.items()))


def cosine(first: dict, second: dict) -> float:
    shared = set(first) & set(second)
    dot = sum(first[term] * second[term] for term in shared)
    norm = math.sqrt(sum(v * v for v in first.values())) * math.sqrt(sum(v * v for v in second.values()))
    return dot / norm if norm else 0.0


def similar(index, doc_id: str, field: str = "body", limit: int = 5) -> list[tuple[str, float]]:
    """Other documents by cosine similarity of their tf-idf vectors (rounded to 6 places),
    most similar first, then by id; documents with similarity 0 are left out."""
    target = term_vector(index, doc_id, field)
    scored = []
    for other in index.docs.ids():
        if other == doc_id:
            continue
        value = round(cosine(target, term_vector(index, other, field)), 6)
        if value > 0:
            scored.append((other, value))
    return sorted(scored, key=lambda pair: (-pair[1], pair[0]))[:limit]


def field_coverage(index) -> dict[str, float]:
    """Share of documents with a non-empty value per field, rounded to 4 places."""
    total = index.doc_count
    return {name: round(sum(1 for doc_id in index.docs.ids() if index.length(name, doc_id)) / total, 4)
            if total else 0.0 for name in index.fields}
