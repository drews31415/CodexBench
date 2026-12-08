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


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-char-table',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): fold maps each character through a cached NFKD-without-combining-marks table, then casefolds (equal to whole-text NFKD since only combining marks reorder); highlighting compares whole WORD matches of the original text through textnorm.folded_words, so offsets never shift.',
        "edits": [
            ('highlight.py',
             'compared after ``textnorm.fold``.\n',
             'compared after ``textnorm.fold``. Words are found in the original text, so a word whose\nfolded form is longer or shorter (``Stra\\u00dfe``) is still marked exactly where it stands.\n'),
            ('highlight.py',
             'import re\n\nfrom textnorm import collapse, fold\n',
             'from textnorm import collapse, fold, folded_words\n'),
            ('highlight.py',
             '    folded = fold(text)\n    spans: set[tuple[int, int]] = set()\n    for term in {fold(term) for term in terms if term}:\n        pattern = r"(?<!\\w)" + re.escape(term) + r"(?!\\w)"\n        spans.update(match.span() for match in re.finditer(pattern, folded))\n    result: list[tuple[int, int]] = []\n    for start, end in sorted(spans):\n        if result and start < result[-1][1]:\n            continue\n        result.append((start, end))\n    return result\n',
             '    wanted = {fold(term) for term in terms if term}\n    if not wanted:\n        return []\n    return [(start, end) for start, end, folded in folded_words(text) if folded in wanted]\n'),
            ('highlight.py',
             '    found = {fold(text[start:end]) for start, end in _spans(text, terms)}\n    return sorted(wanted[key] for key in found if key in wanted)\n',
             '    found = {folded for _, _, folded in folded_words(text) if folded in wanted}\n    return sorted(wanted[key] for key in found)\n'),
            ('textnorm.py',
             '``fold`` turns a word into the form stored in the index: lowercased. Every place that\ncompares words (the tokenizer, the query parser, completion and highlighting) goes through\n``fold`` so that they agree.\n',
             '``fold`` turns a word into the form stored in the index: compatibility-decomposed (NFKD),\nwithout combining marks, case-folded. Every place that compares words (the tokenizer, the\nquery parser, completion and highlighting) goes through ``fold`` so that they agree.\n'),
            ('textnorm.py',
             'import re\n\n',
             'import re\nimport unicodedata\nfrom functools import lru_cache\n\n'),
            ('textnorm.py',
             '\ndef fold(text: str) -> str:\n',
             '\n@lru_cache(maxsize=4096)\ndef _base_chars(char: str) -> str:\n    """NFKD of one character with its combining marks left out.\n\n    Decomposing character by character gives the same base characters as decomposing the\n    whole text: canonical reordering only moves combining marks, and those are dropped.\n    """\n    return "".join(part for part in unicodedata.normalize("NFKD", char) if not unicodedata.combining(part))\n\n\ndef fold(text: str) -> str:\n'),
            ('textnorm.py',
             '    """The comparison form of a word or text."""\n    return text.lower()\n',
             '    """The comparison form of a word or text: NFKD, combining marks removed, casefolded."""\n    return "".join(_base_chars(char) for char in text).casefold()\n\n\ndef folded_words(text: str):\n    """Yield ``(start, end, folded word)`` for every word of ``text``, offsets in ``text``."""\n    for match in WORD.finditer(text):\n        yield match.start(), match.end(), fold(match.group())\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
