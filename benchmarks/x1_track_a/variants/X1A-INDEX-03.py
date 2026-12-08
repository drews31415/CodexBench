"""X1A-INDEX-03 variants, written from the public task package (task.json, base, public checks)."""

_FOLD = '''    return text.lower()
'''
_IMPORT_RE = "import re\n\nWORD"
_SPANS = r'''    folded = fold(text)
    spans: set[tuple[int, int]] = set()
    for term in {fold(term) for term in terms if term}:
        pattern = r"(?<!\w)" + re.escape(term) + r"(?!\w)"
        spans.update(match.span() for match in re.finditer(pattern, folded))
    result: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if result and start < result[-1][1]:
            continue
        result.append((start, end))
    return result
'''

VARIANTS = [
    {
        "name": "alt-word-spans",
        "kind": "alternative",
        "intent": "fold strips combining marks after NFKD and casefolds; highlighting folds each original word span.",
        "edits": [
            ("textnorm.py", _IMPORT_RE, "import re\nimport unicodedata\n\nWORD"),
            ("textnorm.py", _FOLD, '''    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()
'''),
            ("highlight.py", "from textnorm import collapse, fold\n", "from textnorm import collapse, fold, word_spans\n"),
            ("highlight.py", _SPANS, '''    wanted = {fold(term) for term in terms if term}
    return [(start, end) for start, end in word_spans(text) if fold(text[start:end]) in wanted]
'''),
        ],
    },
    {
        "name": "alt-tokenizer-offsets",
        "kind": "alternative",
        "intent": "fold filters Mn characters; highlighting reuses the tokenizer's tokens, which carry folded terms and original offsets.",
        "edits": [
            ("textnorm.py", _IMPORT_RE, "import re\nfrom unicodedata import combining, normalize\n\nWORD"),
            ("textnorm.py", _FOLD, '''    stripped = "".join(c for c in normalize("NFKD", text) if combining(c) == 0)
    return stripped.casefold()
'''),
            ("highlight.py", "from textnorm import collapse, fold\n",
             "from textnorm import collapse, fold\nfrom tokenizer import tokenize\n"),
            ("highlight.py", _SPANS, '''    wanted = set()
    for term in terms:
        if term:
            wanted.add(fold(term))
    return [(token.start, token.end) for token in tokenize(text) if token.term in wanted]
'''),
        ],
    },
    {
        "name": "partial-fold-only",
        "kind": "partial",
        "intent": "Folds accents but keeps searching the folded text for highlights. Violates: marks stay on the original words.",
        "edits": [
            ("textnorm.py", _IMPORT_RE, "import re\nimport unicodedata\n\nWORD"),
            ("textnorm.py", _FOLD, '''    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()
'''),
        ],
    },
    {
        "name": "partial-highlight-only",
        "kind": "partial",
        "intent": "Highlights original word spans but fold still only lowercases. Violates: search ignores accents.",
        "edits": [
            ("highlight.py", "from textnorm import collapse, fold\n", "from textnorm import collapse, fold, word_spans\n"),
            ("highlight.py", _SPANS, '''    wanted = {fold(term) for term in terms if term}
    return [(start, end) for start, end in word_spans(text) if fold(text[start:end]) in wanted]
'''),
        ],
    },
    {
        "name": "partial-nfd-not-nfkd",
        "kind": "partial",
        "intent": "Uses NFD, so compatibility characters such as ligatures are not decomposed. Violates: NFKD folding.",
        "edits": [
            ("textnorm.py", _IMPORT_RE, "import re\nimport unicodedata\n\nWORD"),
            ("textnorm.py", _FOLD, '''    decomposed = unicodedata.normalize("NFD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()
'''),
            ("highlight.py", "from textnorm import collapse, fold\n", "from textnorm import collapse, fold, word_spans\n"),
            ("highlight.py", _SPANS, '''    wanted = {fold(term) for term in terms if term}
    return [(start, end) for start, end in word_spans(text) if fold(text[start:end]) in wanted]
'''),
        ],
    },
]
