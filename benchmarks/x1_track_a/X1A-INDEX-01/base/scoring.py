"""BM25 ranking.

The score of a document for a list of terms is, per field, the BM25 sum over the terms,
multiplied by the field boost, and summed over the fields. ``DEFAULT_BOOSTS`` weights a
title match twice as much as a body match; fields without a boost weigh 1.0.
"""

import math

K1 = 1.2
B = 0.75
DEFAULT_BOOSTS = {"title": 2.0, "body": 1.0}


def idf(doc_count: int, df: int) -> float:
    return math.log(1 + (doc_count - df + 0.5) / (df + 0.5))


def bm25(tf: int, df: int, doc_count: int, length: int, avg_length: float) -> float:
    if tf == 0 or doc_count == 0:
        return 0.0
    norm = 1 - B + B * (length / avg_length if avg_length else 0.0)
    return idf(doc_count, df) * tf * (K1 + 1) / (tf + K1 * norm)


def field_score(index, doc_id: str, terms, field: str) -> float:
    """BM25 sum of ``terms`` in one field of one document."""
    postings = index.postings[field]
    length = index.length(field, doc_id)
    average = index.avg_length(field)
    return sum(bm25(postings.tf(term, doc_id), postings.df(term), index.doc_count, length, average)
               for term in terms)


def score_document(index, doc_id: str, terms, boosts=None) -> float:
    """The boosted score of one document."""
    return sum(DEFAULT_BOOSTS.get(field, 1.0) * field_score(index, doc_id, terms, field)
               for field in index.fields)


def explain(index, doc_id: str, terms, boosts=None) -> dict:
    """Per field: the boost, the BM25 value of each term and the boosted field total."""
    weights = DEFAULT_BOOSTS if boosts is None else boosts
    details = {}
    for field in index.fields:
        boost = weights.get(field, 1.0)
        per_term = {term: round(field_score(index, doc_id, [term], field), 6) for term in terms}
        details[field] = {"boost": boost, "terms": per_term,
                          "total": round(boost * field_score(index, doc_id, terms, field), 6)}
    return details
