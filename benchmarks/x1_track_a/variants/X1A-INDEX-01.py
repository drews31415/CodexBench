"""X1A-INDEX-01 variants, written from the public task package (task.json, base, public checks)."""

_REMOVE_DOC = '''            plist = self._lists.get(term)
            if plist is not None and plist.remove(doc_id):
                changed += 1
'''
_REMOVE_DOC_PRUNE = '''            plist = self._lists.get(term)
            if plist is not None and plist.remove(doc_id):
                changed += 1
                if not plist:
                    del self._lists[term]
'''
_REMOVE = '''            self.postings[name].remove_doc(doc_id, terms)
            self.lengths[name].pop(doc_id, None)
        return doc
'''
_REMOVE_FIXED = '''            self.postings[name].remove_doc(doc_id, terms)
            self.total_length[name] -= self.lengths[name].pop(doc_id, 0)
        return doc
'''
_UPDATE = '''        old = self.docs.replace(doc)
        self._index_fields(doc)
        for name in self.fields:
            self.total_length[name] -= self.lengths[name].get(doc.doc_id, 0)
            self.total_length[name] += len(analyze(doc.get(name), self.stopwords))
        return old
'''

VARIANTS = [
    {
        "name": "alt-unindex-helper",
        "kind": "alternative",
        "intent": "One _unindex_fields helper used by remove and update; Postings drops lists that become empty.",
        "edits": [
            ("postings.py", _REMOVE_DOC, _REMOVE_DOC_PRUNE),
            ("index.py", '''    def add(self, doc: Document) -> None:''', '''    def _unindex_fields(self, doc: Document) -> None:
        for name in self.fields:
            terms = {token.term for token in analyze(doc.get(name), self.stopwords)}
            self.postings[name].remove_doc(doc.doc_id, terms)
            self.total_length[name] -= self.lengths[name].pop(doc.doc_id, 0)

    def add(self, doc: Document) -> None:'''),
            ("index.py", '''        doc = self.docs.remove(doc_id)
        for name in self.fields:
            terms = {token.term for token in analyze(doc.get(name), self.stopwords)}
            self.postings[name].remove_doc(doc_id, terms)
            self.lengths[name].pop(doc_id, None)
        return doc
''', '''        doc = self.docs.remove(doc_id)
        self._unindex_fields(doc)
        return doc
'''),
            ("index.py", _UPDATE, '''        old = self.docs.replace(doc)
        self._unindex_fields(old)
        self._index_fields(doc)
        return old
'''),
        ],
    },
    {
        "name": "alt-full-sweep",
        "kind": "alternative",
        "intent": "Remove the id from every term of every field and recompute total lengths from the per-document lengths.",
        "edits": [
            ("postings.py", '''    def remove_doc(self, doc_id: str, terms=None) -> int:''', '''    def _prune(self, term: str) -> None:
        plist = self._lists.get(term)
        if plist is not None and len(plist) == 0:
            del self._lists[term]

    def remove_doc(self, doc_id: str, terms=None) -> int:'''),
            ("postings.py", _REMOVE_DOC, '''            plist = self._lists.get(term)
            if plist is not None and plist.remove(doc_id):
                changed += 1
            self._prune(term)
'''),
            ("index.py", _REMOVE, '''            self.postings[name].remove_doc(doc_id)
            self.lengths[name].pop(doc_id, None)
            self.total_length[name] = sum(self.lengths[name].values())
        return doc
'''),
            ("index.py", _UPDATE, '''        old = self.docs.replace(doc)
        for name in self.fields:
            self.postings[name].remove_doc(doc.doc_id)
        self._index_fields(doc)
        for name in self.fields:
            self.total_length[name] = sum(self.lengths[name].values())
        return old
'''),
        ],
    },
    {
        "name": "partial-prune-only",
        "kind": "partial",
        "intent": "Drops empty posting lists but leaves the length totals and update untouched. Violates: index equals a rebuild.",
        "edits": [("postings.py", _REMOVE_DOC, _REMOVE_DOC_PRUNE)],
    },
    {
        "name": "partial-remove-only",
        "kind": "partial",
        "intent": "Fixes remove (pruning and totals) but update still adds new postings over the old ones. Violates: update drops the old text.",
        "edits": [
            ("postings.py", _REMOVE_DOC, _REMOVE_DOC_PRUNE),
            ("index.py", _REMOVE, _REMOVE_FIXED),
        ],
    },
    {
        "name": "partial-update-as-readd",
        "kind": "partial",
        "intent": "Implements update as remove followed by add, which moves the document to the end of the store. Violates: update keeps the store order.",
        "edits": [
            ("postings.py", _REMOVE_DOC, _REMOVE_DOC_PRUNE),
            ("index.py", _REMOVE, _REMOVE_FIXED),
            ("index.py", _UPDATE, '''        old = self.remove(doc.doc_id)
        self.add(doc)
        return old
'''),
        ],
    },
]
