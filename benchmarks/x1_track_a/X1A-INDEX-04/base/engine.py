"""``SearchEngine``: index, searcher, highlighting and suggestions behind one object."""

import loader
import snapshot
from analysis import similar
from docstore import Document
from highlight import snippet
from index import DEFAULT_FIELDS, InvertedIndex
from query_parser import parse_query
from scoring import explain
from search import Searcher
from suggest import complete, did_you_mean
from tokenizer import STOPWORDS


class SearchEngine:
    def __init__(self, fields=DEFAULT_FIELDS, stopwords=STOPWORDS):
        self.index = InvertedIndex(fields, stopwords)
        self.searcher = Searcher(self.index)

    def add(self, doc_id: str, **fields) -> None:
        self.index.add(Document(doc_id, fields))

    def update(self, doc_id: str, **fields) -> None:
        self.index.update(Document(doc_id, fields))

    def remove(self, doc_id: str) -> None:
        self.index.remove(doc_id)

    def search(self, text: str, page: int = 1, size: int = 10, boosts=None):
        return self.searcher.search(text, page, size, boosts)

    def explain(self, text: str, doc_id: str, boosts=None) -> dict:
        query = parse_query(text, self.index.stopwords)
        return explain(self.index, doc_id, query.score_terms(), boosts)

    def render(self, text: str, field: str = "body", page: int = 1, size: int = 10, width: int = 60) -> list[str]:
        """One line per hit: ``doc_id (score): snippet``, score rounded to 3 places."""
        results = self.search(text, page, size)
        terms = parse_query(text, self.index.stopwords).score_terms()
        lines = []
        for hit in results.hits:
            doc = self.index.docs.get(hit.doc_id)
            lines.append(f"{hit.doc_id} ({hit.score:.3f}): {snippet(doc.get(field), terms, width)}")
        return lines

    def complete(self, prefix: str, limit: int = 5) -> list[str]:
        return complete(self.index, prefix, limit)

    def did_you_mean(self, word: str):
        return did_you_mean(self.index, word)

    def stats(self) -> dict:
        return self.index.stats()

    def load(self, text: str) -> list[str]:
        """Add the documents of a loader-format text; return their ids."""
        return loader.load_text(self.index, text)

    def dump(self) -> str:
        return loader.dump_text(self.index)

    def similar(self, doc_id: str, limit: int = 5) -> list[tuple[str, float]]:
        return similar(self.index, doc_id, "body", limit)

    def check(self) -> list[str]:
        """Differences between the live index and a rebuild of it (none when healthy)."""
        return snapshot.consistency_problems(self.index)
