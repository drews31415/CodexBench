"""Documents and the document store.

A document has a non-empty text id and a dict of text fields. The store keeps documents in
the order they were added; replacing a document keeps its place.
"""

from dataclasses import dataclass, field

from index_errors import DocumentError


@dataclass(frozen=True)
class Document:
    doc_id: str
    fields: dict = field(default_factory=dict)

    def __post_init__(self):
        if not isinstance(self.doc_id, str) or not self.doc_id.strip():
            raise DocumentError(f"bad document id: {self.doc_id!r}")
        for name, value in self.fields.items():
            if not isinstance(value, str):
                raise DocumentError(f"{self.doc_id}: field {name} must be text")

    def get(self, name: str) -> str:
        return self.fields.get(name, "")


class DocStore:
    def __init__(self):
        self._docs: dict[str, Document] = {}

    def add(self, doc: Document) -> None:
        if doc.doc_id in self._docs:
            raise DocumentError(f"duplicate document: {doc.doc_id}")
        self._docs[doc.doc_id] = doc

    def replace(self, doc: Document) -> Document:
        """Store ``doc`` in place of the document with the same id; return the old one."""
        old = self.get(doc.doc_id)
        self._docs[doc.doc_id] = doc
        return old

    def get(self, doc_id: str) -> Document:
        try:
            return self._docs[doc_id]
        except KeyError:
            raise DocumentError(f"unknown document: {doc_id}") from None

    def remove(self, doc_id: str) -> Document:
        doc = self.get(doc_id)
        del self._docs[doc_id]
        return doc

    def ids(self) -> list[str]:
        """Document ids in store order."""
        return list(self._docs)

    def all(self) -> list[Document]:
        return list(self._docs.values())

    def where(self, field_name: str, value: str) -> list[str]:
        """Ids of documents whose field equals ``value`` exactly, in store order."""
        return [doc.doc_id for doc in self._docs.values() if doc.get(field_name) == value]

    def field_names(self) -> list[str]:
        """Every field name used by some document, sorted."""
        return sorted({name for doc in self._docs.values() for name in doc.fields})

    def __contains__(self, doc_id: str) -> bool:
        return doc_id in self._docs

    def __len__(self) -> int:
        return len(self._docs)
