"""Postings: for each term, the documents that contain it and the token positions."""


class PostingList:
    def __init__(self):
        self._positions: dict[str, list[int]] = {}

    def add(self, doc_id: str, position: int) -> None:
        self._positions.setdefault(doc_id, []).append(position)

    def positions(self, doc_id: str) -> list[int]:
        return list(self._positions.get(doc_id, ()))

    def tf(self, doc_id: str) -> int:
        return len(self._positions.get(doc_id, ()))

    def docs(self) -> list[str]:
        return sorted(self._positions)

    def remove(self, doc_id: str) -> bool:
        return self._positions.pop(doc_id, None) is not None

    @property
    def df(self) -> int:
        return len(self._positions)

    def __contains__(self, doc_id: str) -> bool:
        return doc_id in self._positions

    def __len__(self) -> int:
        return len(self._positions)


class Postings:
    """The postings of one field."""

    def __init__(self):
        self._lists: dict[str, PostingList] = {}

    def add_tokens(self, doc_id: str, tokens) -> None:
        for token in tokens:
            self._lists.setdefault(token.term, PostingList()).add(doc_id, token.position)

    def remove_doc(self, doc_id: str, terms=None) -> int:
        """Remove ``doc_id`` from the given terms (all terms by default); return how many lists changed."""
        changed = 0
        for term in list(self._lists) if terms is None else terms:
            plist = self._lists.get(term)
            if plist is not None and plist.remove(doc_id):
                changed += 1
        return changed

    def get(self, term: str) -> PostingList | None:
        return self._lists.get(term)

    def df(self, term: str) -> int:
        plist = self._lists.get(term)
        return plist.df if plist is not None else 0

    def tf(self, term: str, doc_id: str) -> int:
        plist = self._lists.get(term)
        return plist.tf(doc_id) if plist is not None else 0

    def has(self, term: str, doc_id: str) -> bool:
        plist = self._lists.get(term)
        return plist is not None and doc_id in plist

    def collection_frequency(self, term: str) -> int:
        """Occurrences of ``term`` over all documents of the field."""
        plist = self._lists.get(term)
        return sum(plist.tf(doc_id) for doc_id in plist.docs()) if plist is not None else 0

    def doc_terms(self, doc_id: str) -> list[str]:
        """Terms of the field that occur in ``doc_id``, sorted."""
        return sorted(term for term, plist in self._lists.items() if doc_id in plist)

    def terms(self) -> list[str]:
        """The vocabulary of the field, sorted."""
        return sorted(self._lists)

    def __contains__(self, term: str) -> bool:
        return term in self._lists

    def __len__(self) -> int:
        return len(self._lists)
