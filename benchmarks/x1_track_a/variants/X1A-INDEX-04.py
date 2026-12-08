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
