"""X1A-INDEX-04 variants, written from the public task package (task.json, base, public checks)."""

_SCORE = '''    return sum(DEFAULT_BOOSTS.get(field, 1.0) * field_score(index, doc_id, terms, field)
               for field in index.fields)
'''
_EXPLAIN_WEIGHTS = '''    weights = DEFAULT_BOOSTS if boosts is None else boosts
'''
_SORT = '''        return sorted(hits, key=lambda hit: -hit.score)
'''
_SEARCH = '''        query = parse_query(text, self.index.stopwords)
        ranked = self.rank(query, boosts)
'''

VARIANTS = [
    {
        "name": "alt-weights-helper",
        "kind": "alternative",
        "intent": "A weights() helper validates boosts for score and explain; rank sorts on (-rounded score, id); search validates paging.",
        "edits": [
            ("scoring.py", '''def score_document(''', '''def weights(boosts=None) -> dict:
    """The boost table to use; raise ``ValueError`` for a negative or non-numeric boost."""
    table = DEFAULT_BOOSTS if boosts is None else boosts
    for field, value in table.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError(f"bad boost for {field}: {value!r}")
    return table


def score_document('''),
            ("scoring.py", _SCORE, '''    table = weights(boosts)
    return sum(table.get(field, 1.0) * field_score(index, doc_id, terms, field) for field in index.fields)
'''),
            ("scoring.py", _EXPLAIN_WEIGHTS, "    weights_ = weights(boosts)\n"),
            ("scoring.py", "        boost = weights.get(field, 1.0)\n", "        boost = weights_.get(field, 1.0)\n"),
            ("search.py", _SORT, "        return sorted(hits, key=lambda hit: (-round(hit.score, 9), hit.doc_id))\n"),
            ("search.py", _SEARCH, '''        for name, value in (("page", page), ("size", size)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer, not {value!r}")
        query = parse_query(text, self.index.stopwords)
        ranked = self.rank(query, boosts)
'''),
        ],
    },
    {
        "name": "alt-two-pass-sort",
        "kind": "alternative",
        "intent": "Boost lookup inline per field with a check function; two stable sorts (by id, then by rounded score).",
        "edits": [
            ("scoring.py", _SCORE, '''    table = _checked(DEFAULT_BOOSTS if boosts is None else boosts)
    total = 0.0
    for field in index.fields:
        total += table.get(field, 1.0) * field_score(index, doc_id, terms, field)
    return total


def _checked(table: dict) -> dict:
    for value in table.values():
        if type(value) not in (int, float) or value < 0:
            raise ValueError(f"boosts must be non-negative numbers: {table!r}")
    return table
'''),
            ("scoring.py", _EXPLAIN_WEIGHTS, "    weights = _checked(DEFAULT_BOOSTS if boosts is None else boosts)\n"),
            ("search.py", _SORT, '''        by_id = sorted(hits, key=lambda hit: hit.doc_id)
        return sorted(by_id, key=lambda hit: round(hit.score, 9), reverse=True)
'''),
            ("search.py", _SEARCH, '''        if type(page) is not int or type(size) is not int or page < 1 or size < 1:
            raise ValueError("page and size must be integers of at least 1")
        query = parse_query(text, self.index.stopwords)
        ranked = self.rank(query, boosts)
'''),
        ],
    },
    {
        "name": "partial-boosts-only",
        "kind": "partial",
        "intent": "Uses the given boosts but keeps store order for ties and does not check paging. Violates: ties by id; paging checks.",
        "edits": [
            ("scoring.py", _SCORE, '''    table = DEFAULT_BOOSTS if boosts is None else boosts
    for value in table.values():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError("bad boost")
    return sum(table.get(field, 1.0) * field_score(index, doc_id, terms, field) for field in index.fields)
'''),
        ],
    },
    {
        "name": "partial-no-boost-check",
        "kind": "partial",
        "intent": "Ranks and pages correctly but accepts negative boosts. Violates: boosts are non-negative numbers.",
        "edits": [
            ("scoring.py", _SCORE, '''    table = DEFAULT_BOOSTS if boosts is None else boosts
    return sum(table.get(field, 1.0) * field_score(index, doc_id, terms, field) for field in index.fields)
'''),
            ("search.py", _SORT, "        return sorted(hits, key=lambda hit: (-round(hit.score, 9), hit.doc_id))\n"),
            ("search.py", _SEARCH, '''        if not isinstance(page, int) or not isinstance(size, int) or page < 1 or size < 1:
            raise ValueError("bad page")
        query = parse_query(text, self.index.stopwords)
        ranked = self.rank(query, boosts)
'''),
        ],
    },
    {
        "name": "partial-exact-score-ties",
        "kind": "partial",
        "intent": "Breaks ties by id but compares raw float scores. Violates: scores are compared rounded to 9 places.",
        "edits": [
            ("scoring.py", _SCORE, '''    table = DEFAULT_BOOSTS if boosts is None else boosts
    for value in table.values():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError("bad boost")
    return sum(table.get(field, 1.0) * field_score(index, doc_id, terms, field) for field in index.fields)
'''),
            ("search.py", _SORT, "        return sorted(hits, key=lambda hit: (-hit.score, hit.doc_id))\n"),
            ("search.py", _SEARCH, '''        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise ValueError("page must be a positive integer")
        if isinstance(size, bool) or not isinstance(size, int) or size < 1:
            raise ValueError("size must be a positive integer")
        query = parse_query(text, self.index.stopwords)
        ranked = self.rank(query, boosts)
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
        "name": 'alt-independent-heap-pages',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): one field_weights resolver validates boosts (dict or None, non-negative non-bool numbers, missing fields 1.0) for score_document and explain; a rank_key of (-round(score, 9), doc_id) gives a total order and each page is cut from heapq.nsmallest(page*size) after page/size validation.',
        "edits": [
            ('scoring.py',
             '\ndef score_document(index, doc_id: str, terms, boosts=None) -> float:\n',
             '\ndef _valid_weight(value) -> bool:\n    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0\n\n\ndef field_weights(fields, boosts=None) -> dict:\n    """The boost of each field: ``DEFAULT_BOOSTS`` when ``boosts`` is None, else the given\n    dict; a field the dict does not name weighs 1.0. Raise ``ValueError`` for a weight that\n    is not a non-negative int or float (bools are not weights)."""\n    if boosts is None:\n        chosen = DEFAULT_BOOSTS\n    elif isinstance(boosts, dict):\n        chosen = boosts\n    else:\n        raise ValueError(f"boosts must be a dict or None, not {type(boosts).__name__}")\n    bad = sorted(str(name) for name, value in chosen.items() if not _valid_weight(value))\n    if bad:\n        raise ValueError(f"field boosts must be non-negative numbers: {\', \'.join(bad)}")\n    return {field: chosen.get(field, 1.0) for field in fields}\n\n\ndef score_document(index, doc_id: str, terms, boosts=None) -> float:\n'),
            ('scoring.py',
             '    return sum(DEFAULT_BOOSTS.get(field, 1.0) * field_score(index, doc_id, terms, field)\n               for field in index.fields)\n',
             '    weights = field_weights(index.fields, boosts)\n    return sum(weights[field] * field_score(index, doc_id, terms, field) for field in index.fields)\n'),
            ('scoring.py',
             '    weights = DEFAULT_BOOSTS if boosts is None else boosts\n',
             '    weights = field_weights(index.fields, boosts)\n'),
            ('scoring.py',
             '        boost = weights.get(field, 1.0)\n',
             '        boost = weights[field]\n'),
            ('search.py',
             '``scoring.score_document`` and returns one page of hits, best score first.\n',
             '``scoring.score_document`` and returns one page of hits, best score first. The order is\ntotal: score (compared at 9 decimal places) descending, then document id ascending, so pages\n1..n put together give every hit exactly once.\n'),
            ('search.py',
             '\nfrom dataclasses import dataclass, field\n',
             '\nimport heapq\nfrom dataclasses import dataclass, field\n'),
            ('search.py',
             'from scoring import score_document\n',
             'from scoring import field_weights, score_document\n\nSCORE_PLACES = 9\n\n\ndef rank_key(hit) -> tuple:\n    """Sort key of a hit: higher (rounded) score first, then the smaller id."""\n    return (-round(hit.score, SCORE_PLACES), hit.doc_id)\n\n\ndef _positive_int(name: str, value) -> int:\n    if not isinstance(value, int) or value < 1:\n        raise ValueError(f"{name} must be an int of at least 1, not {value!r}")\n    return value\n'),
            ('search.py',
             '\n    def rank(self, query: Query, boosts=None) -> list[Hit]:\n',
             '\n    def _hits(self, query: Query, boosts=None) -> list[Hit]:\n        field_weights(self.index.fields, boosts)  # reject bad boosts even when nothing matches\n        terms = query.score_terms()\n        return [Hit(doc_id, score_document(self.index, doc_id, terms, boosts)) for doc_id in self.match(query)]\n\n    def rank(self, query: Query, boosts=None) -> list[Hit]:\n'),
            ('search.py',
             '        terms = query.score_terms()\n        hits = [Hit(doc_id, score_document(self.index, doc_id, terms, boosts)) for doc_id in self.match(query)]\n        return sorted(hits, key=lambda hit: -hit.score)\n',
             '        return sorted(self._hits(query, boosts), key=rank_key)\n'),
            ('search.py',
             '    def search(self, text: str, page: int = 1, size: int = 10, boosts=None) -> Results:\n        query = parse_query(text, self.index.stopwords)\n',
             '    def search(self, text: str, page: int = 1, size: int = 10, boosts=None) -> Results:\n        page, size = _positive_int("page", page), _positive_int("size", size)\n        query = parse_query(text, self.index.stopwords)\n'),
            ('search.py',
             '        ranked = self.rank(query, boosts)\n        start = (page - 1) * size\n        return Results(len(ranked), page, size, ranked[start:start + size])\n',
             '        hits = self._hits(query, boosts)\n        # Only the first page * size hits of the total order are needed for this page.\n        leading = heapq.nsmallest(page * size, hits, key=rank_key)\n        return Results(len(hits), page, size, leading[(page - 1) * size:])\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
