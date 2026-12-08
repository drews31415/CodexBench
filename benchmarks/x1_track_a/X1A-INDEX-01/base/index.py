"""The inverted index: per-field postings plus the statistics used for ranking.

For every field the index keeps the postings, the length of the field in each document
(number of analyzed tokens) and the total length over all documents, from which the
average field length is derived.
"""

from docstore import Document, DocStore
from index_errors import DocumentError
from postings import Postings
from tokenizer import STOPWORDS, analyze

DEFAULT_FIELDS = ("title", "body")


class InvertedIndex:
    def __init__(self, fields=DEFAULT_FIELDS, stopwords=STOPWORDS):
        if not fields:
            raise ValueError("an index needs at least one field")
        self.fields = tuple(fields)
        self.stopwords = frozenset(stopwords)
        self.docs = DocStore()
        self.postings = {name: Postings() for name in self.fields}
        self.lengths: dict[str, dict[str, int]] = {name: {} for name in self.fields}
        self.total_length = {name: 0 for name in self.fields}

    def _check_fields(self, doc: Document) -> None:
        unknown = sorted(set(doc.fields) - set(self.fields))
        if unknown:
            raise DocumentError(f"{doc.doc_id}: unknown fields {', '.join(unknown)}")

    def _index_fields(self, doc: Document) -> None:
        for name in self.fields:
            tokens = analyze(doc.get(name), self.stopwords)
            self.postings[name].add_tokens(doc.doc_id, tokens)
            self.lengths[name][doc.doc_id] = len(tokens)
            self.total_length[name] += len(tokens)

    def add(self, doc: Document) -> None:
        self._check_fields(doc)
        self.docs.add(doc)
        self._index_fields(doc)

    def remove(self, doc_id: str) -> Document:
        doc = self.docs.remove(doc_id)
        for name in self.fields:
            terms = {token.term for token in analyze(doc.get(name), self.stopwords)}
            self.postings[name].remove_doc(doc_id, terms)
            self.lengths[name].pop(doc_id, None)
        return doc

    def update(self, doc: Document) -> Document:
        """Replace the stored document with the same id and index its new text."""
        self._check_fields(doc)
        old = self.docs.replace(doc)
        self._index_fields(doc)
        for name in self.fields:
            self.total_length[name] -= self.lengths[name].get(doc.doc_id, 0)
            self.total_length[name] += len(analyze(doc.get(name), self.stopwords))
        return old

    def __contains__(self, doc_id: str) -> bool:
        return doc_id in self.docs

    def __len__(self) -> int:
        return len(self.docs)

    @property
    def doc_count(self) -> int:
        return len(self.docs)

    def length(self, field: str, doc_id: str) -> int:
        return self.lengths[field].get(doc_id, 0)

    def avg_length(self, field: str) -> float:
        if not self.docs:
            return 0.0
        return self.total_length[field] / len(self.docs)

    def df(self, field: str, term: str) -> int:
        return self.postings[field].df(term)

    def doc_frequency(self, term: str) -> int:
        """Number of documents with ``term`` in any field."""
        docs: set[str] = set()
        for name in self.fields:
            plist = self.postings[name].get(term)
            if plist is not None:
                docs.update(plist.docs())
        return len(docs)

    def documents_with(self, term: str) -> list[str]:
        """Ids of documents with ``term`` in any field, in store order."""
        return [doc_id for doc_id in self.docs.ids()
                if any(self.postings[name].has(term, doc_id) for name in self.fields)]

    def positions(self, field: str, term: str, doc_id: str) -> list[int]:
        plist = self.postings[field].get(term)
        return plist.positions(doc_id) if plist is not None else []

    def vocabulary(self, field: str | None = None) -> list[str]:
        """Sorted terms of one field, or of all fields."""
        names = self.fields if field is None else (field,)
        found: set[str] = set()
        for name in names:
            found.update(self.postings[name].terms())
        return sorted(found)

    def stats(self) -> dict:
        """Document count, per-field vocabulary size and average length (rounded to 4 places)."""
        return {
            "documents": self.doc_count,
            "fields": {name: {"terms": len(self.postings[name].terms()),
                              "avg_length": round(self.avg_length(name), 4)} for name in self.fields},
        }
