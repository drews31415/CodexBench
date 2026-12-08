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


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-forward-record',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): the index keeps a forward record (doc id -> field -> indexed terms) and one _unindex step used by remove and update takes out exactly those postings and lengths before re-indexing; Postings.remove_doc deletes a list once its last document is gone.',
        "edits": [
            ('index.py',
             'average field length is derived.\n"""\n',
             'average field length is derived.\n\nA forward record (document id -> field -> the terms indexed for it) remembers exactly what\nwas put in, so removal and update take out that and nothing else, and every statistic\nstays what a fresh build over the current documents would give.\n"""\n'),
            ('index.py',
             '        self.total_length = {name: 0 for name in self.fields}\n\n',
             '        self.total_length = {name: 0 for name in self.fields}\n        self._forward: dict[str, dict[str, frozenset]] = {}\n\n'),
            ('index.py',
             '    def _index_fields(self, doc: Document) -> None:\n        for name in self.fields:\n',
             '    def _index_fields(self, doc: Document) -> None:\n        record = {}\n        for name in self.fields:\n'),
            ('index.py',
             '            self.total_length[name] += len(tokens)\n\n',
             '            self.total_length[name] += len(tokens)\n            record[name] = frozenset(token.term for token in tokens)\n        self._forward[doc.doc_id] = record\n\n    def _unindex(self, doc_id: str, old: Document) -> None:\n        """Take out what was indexed for ``doc_id`` (``old`` is its stored document)."""\n        record = self._forward.pop(doc_id, None)\n        for name in self.fields:\n            if record is not None:\n                terms = record[name]\n            else:\n                terms = {token.term for token in analyze(old.get(name), self.stopwords)}\n            self.postings[name].remove_doc(doc_id, sorted(terms))\n            self.total_length[name] -= self.lengths[name].pop(doc_id, 0)\n\n'),
            ('index.py',
             '        for name in self.fields:\n            terms = {token.term for token in analyze(doc.get(name), self.stopwords)}\n            self.postings[name].remove_doc(doc_id, terms)\n            self.lengths[name].pop(doc_id, None)\n',
             '        self._unindex(doc_id, doc)\n'),
            ('index.py',
             '        """Replace the stored document with the same id and index its new text."""\n',
             '        """Replace the stored document with the same id (keeping its place in the store),\n        take its old text out of the index and index its new text."""\n'),
            ('index.py',
             '        old = self.docs.replace(doc)\n        self._index_fields(doc)\n',
             '        old = self.docs.replace(doc)\n        self._unindex(doc.doc_id, old)\n        self._index_fields(doc)\n'),
            ('index.py',
             '        for name in self.fields:\n            self.total_length[name] -= self.lengths[name].get(doc.doc_id, 0)\n            self.total_length[name] += len(analyze(doc.get(name), self.stopwords))\n',
             ''),
            ('postings.py',
             '                changed += 1\n        return changed\n',
             '                changed += 1\n                if not len(plist):\n                    # No document left: the term leaves the vocabulary of the field.\n                    del self._lists[term]\n        return changed\n'),
        ],
    },
    {
        "name": 'partial-independent-stale-shared-terms',
        "kind": 'partial',
        "intent": 'Independent (public-only session) partial: remove fixes lengths and empty lists are pruned, but update only takes out terms that left the document; terms kept by the new text keep their old positions next to the new ones, so tf and positions differ from a fresh build (spec item 1 positions/score unmet; df, vocabulary and lengths still agree).',
        "edits": [
            ('index.py',
             '            self.lengths[name].pop(doc_id, None)\n',
             '            self.total_length[name] -= self.lengths[name].pop(doc_id, 0)\n'),
            ('index.py',
             '        old = self.docs.replace(doc)\n        self._index_fields(doc)\n',
             '        old = self.docs.replace(doc)\n        for name in self.fields:\n            # Terms the new text no longer has leave the postings of this document.\n            before = {token.term for token in analyze(old.get(name), self.stopwords)}\n            after = {token.term for token in analyze(doc.get(name), self.stopwords)}\n            self.postings[name].remove_doc(doc.doc_id, sorted(before - after))\n            self.total_length[name] -= self.lengths[name].pop(doc.doc_id, 0)\n        self._index_fields(doc)\n'),
            ('index.py',
             '        for name in self.fields:\n            self.total_length[name] -= self.lengths[name].get(doc.doc_id, 0)\n            self.total_length[name] += len(analyze(doc.get(name), self.stopwords))\n',
             ''),
            ('postings.py',
             '                changed += 1\n        return changed\n',
             '                changed += 1\n                if not plist.df:\n                    del self._lists[term]\n        return changed\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
