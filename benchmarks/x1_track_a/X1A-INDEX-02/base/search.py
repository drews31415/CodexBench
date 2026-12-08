"""Matching and ranking.

``Searcher.search`` finds the documents that satisfy the query, scores them with
``scoring.score_document`` and returns one page of hits, best score first.
"""

from dataclasses import dataclass, field

from query_parser import Query, parse_query
from scoring import score_document


@dataclass(frozen=True)
class Hit:
    doc_id: str
    score: float


@dataclass
class Results:
    total: int
    page: int
    size: int
    hits: list = field(default_factory=list)

    @property
    def pages(self) -> int:
        return (self.total + self.size - 1) // self.size

    def ids(self) -> list[str]:
        return [hit.doc_id for hit in self.hits]

    def to_dict(self, places: int = 6) -> dict:
        return {"total": self.total, "page": self.page, "size": self.size, "pages": self.pages,
                "hits": [{"id": hit.doc_id, "score": round(hit.score, places)} for hit in self.hits]}


class Searcher:
    def __init__(self, index):
        self.index = index

    def _has(self, doc_id: str, term: str, fields=None) -> bool:
        names = self.index.fields if fields is None else fields
        return any(name in self.index.postings and self.index.postings[name].has(term, doc_id) for name in names)

    def _phrase_in_field(self, doc_id: str, phrase, name: str) -> bool:
        postings = self.index.postings[name]
        lists = [postings.get(term) for term in phrase]
        if any(plist is None or doc_id not in plist for plist in lists):
            return False
        others = [set(plist.positions(doc_id)) for plist in lists[1:]]
        return any(all(start + offset in positions for offset, positions in enumerate(others, start=1))
                   for start in lists[0].positions(doc_id))

    def _has_phrase(self, doc_id: str, phrase) -> bool:
        return any(self._phrase_in_field(doc_id, phrase, name) for name in self.index.fields)

    def matches(self, query: Query, doc_id: str) -> bool:
        return (all(self._has(doc_id, term) for term in query.terms)
                and all(self._has(doc_id, term, (name,)) for name, term in query.fielded)
                and all(self._has_phrase(doc_id, phrase) for phrase in query.phrases)
                and not any(self._has(doc_id, term) for term in query.excluded))

    def reasons(self, query: Query, doc_id: str) -> list[str]:
        """Why a document does not match, one line per failed condition (empty when it matches)."""
        failed = [f"missing {term}" for term in query.terms if not self._has(doc_id, term)]
        failed += [f"missing {name}:{term}" for name, term in query.fielded if not self._has(doc_id, term, (name,))]
        failed += ['missing "' + " ".join(phrase) + '"' for phrase in query.phrases
                   if not self._has_phrase(doc_id, phrase)]
        failed += [f"contains {term}" for term in query.excluded if self._has(doc_id, term)]
        return failed

    def match(self, query: Query) -> list[str]:
        """Ids of the matching documents, in store order."""
        return [doc_id for doc_id in self.index.docs.ids() if self.matches(query, doc_id)]

    def rank(self, query: Query, boosts=None) -> list[Hit]:
        terms = query.score_terms()
        hits = [Hit(doc_id, score_document(self.index, doc_id, terms, boosts)) for doc_id in self.match(query)]
        return sorted(hits, key=lambda hit: -hit.score)

    def search(self, text: str, page: int = 1, size: int = 10, boosts=None) -> Results:
        query = parse_query(text, self.index.stopwords)
        ranked = self.rank(query, boosts)
        start = (page - 1) * size
        return Results(len(ranked), page, size, ranked[start:start + size])

    def count(self, text: str) -> int:
        return len(self.match(parse_query(text, self.index.stopwords)))
