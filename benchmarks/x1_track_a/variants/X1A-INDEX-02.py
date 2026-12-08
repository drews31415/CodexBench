"""X1A-INDEX-02 variants, written from the public task package (task.json, base, public checks)."""

_ANALYZE = '''    kept = [token for token in tokenize(text) if token.term not in stopwords]
    return [replace(token, position=index) for index, token in enumerate(kept)]
'''
_ANALYZE_KEEP = '''    return [token for token in tokenize(text) if token.term not in stopwords]
'''
_PHRASE_TERMS = '''    return tuple(token.term for token in analyze(text, stopwords))
'''
_IN_FIELD = '''        others = [set(plist.positions(doc_id)) for plist in lists[1:]]
        return any(all(start + offset in positions for offset, positions in enumerate(others, start=1))
                   for start in lists[0].positions(doc_id))
'''

VARIANTS = [
    {
        "name": "alt-offsets-field",
        "kind": "alternative",
        "intent": "Query keeps a parallel phrase_offsets tuple; the searcher looks the offsets up by phrase index.",
        "edits": [
            ("tokenizer.py", _ANALYZE, _ANALYZE_KEEP),
            ("query_parser.py", '''    fielded: tuple = ()
''', '''    fielded: tuple = ()
    phrase_offsets: tuple = ()

    def offsets_of(self, phrase) -> tuple:
        for candidate, offsets in zip(self.phrases, self.phrase_offsets):
            if candidate == phrase:
                return offsets
        return tuple(range(len(phrase)))
'''),
            ("query_parser.py", '''def parse_query(text: str, stopwords=STOPWORDS) -> Query:
    required: list[str] = []
    phrases: list[tuple] = []
''', '''def phrase_offsets(text: str, stopwords=STOPWORDS) -> tuple:
    """Word distance of each phrase term from the first one."""
    tokens = analyze(text, stopwords)
    return tuple(token.position - tokens[0].position for token in tokens)


def parse_query(text: str, stopwords=STOPWORDS) -> Query:
    required: list[str] = []
    phrases: list[tuple] = []
    offsets: list[tuple] = []
'''),
            ("query_parser.py", '''            elif phrase:
                phrases.append(phrase)
''', '''            elif phrase:
                phrases.append(phrase)
                offsets.append(phrase_offsets(part, stopwords))
'''),
            ("query_parser.py", "    query = Query(tuple(required), tuple(phrases), tuple(excluded), tuple(fielded))\n",
             "    query = Query(tuple(required), tuple(phrases), tuple(excluded), tuple(fielded), tuple(offsets))\n"),
            ("search.py", '''    def _phrase_in_field(self, doc_id: str, phrase, name: str) -> bool:''',
             '''    def _phrase_in_field(self, doc_id: str, phrase, name: str, offsets=None) -> bool:'''),
            ("search.py", _IN_FIELD, '''        offsets = offsets if offsets is not None else range(len(phrase))
        sets = [set(plist.positions(doc_id)) for plist in lists]
        return any(all(start + offset in positions for offset, positions in zip(offsets, sets))
                   for start in sets[0])
'''),
            ("search.py", '''    def _has_phrase(self, doc_id: str, phrase) -> bool:
        return any(self._phrase_in_field(doc_id, phrase, name) for name in self.index.fields)
''', '''    def _has_phrase(self, doc_id: str, phrase, offsets=None) -> bool:
        return any(self._phrase_in_field(doc_id, phrase, name, offsets) for name in self.index.fields)
'''),
            ("search.py", "                and all(self._has_phrase(doc_id, phrase) for phrase in query.phrases)\n",
             "                and all(self._has_phrase(doc_id, phrase, query.offsets_of(phrase)) for phrase in query.phrases)\n"),
            ("search.py", '''        failed += ['missing "' + " ".join(phrase) + '"' for phrase in query.phrases
                   if not self._has_phrase(doc_id, phrase)]''', '''        failed += ['missing "' + " ".join(phrase) + '"' for phrase in query.phrases
                   if not self._has_phrase(doc_id, phrase, query.offsets_of(phrase))]'''),
        ],
    },
    {
        "name": "alt-phrase-tuple-subclass",
        "kind": "alternative",
        "intent": "A Phrase tuple subclass carries its offsets, so describe and score_terms keep working on plain terms.",
        "edits": [
            ("tokenizer.py", _ANALYZE, '''    return [token for token in tokenize(text) if token.term not in stopwords]  # positions keep gaps
'''),
            ("query_parser.py", '''@dataclass(frozen=True)
class Query:''', '''class Phrase(tuple):
    """Phrase terms; ``offsets`` holds each term's word distance from the first term."""

    def __new__(cls, terms, offsets):
        phrase = super().__new__(cls, terms)
        phrase.offsets = tuple(offsets)
        return phrase


@dataclass(frozen=True)
class Query:'''),
            ("query_parser.py", _PHRASE_TERMS, '''    tokens = analyze(text, stopwords)
    if not tokens:
        return ()
    first = tokens[0].position
    return Phrase((token.term for token in tokens), (token.position - first for token in tokens))
'''),
            ("search.py", _IN_FIELD, '''        offsets = getattr(phrase, "offsets", tuple(range(len(phrase))))
        wanted = list(zip(offsets[1:], (set(plist.positions(doc_id)) for plist in lists[1:])))
        return any(all(start + offset in positions for offset, positions in wanted)
                   for start in lists[0].positions(doc_id))
'''),
        ],
    },
    {
        "name": "partial-tokenizer-only",
        "kind": "partial",
        "intent": "Keeps the gaps in document positions but the query still expects adjacent terms. Violates: phrases keep their stopword gaps.",
        "edits": [("tokenizer.py", _ANALYZE, _ANALYZE_KEEP)],
    },
    {
        "name": "partial-query-only",
        "kind": "partial",
        "intent": "Gives phrases gap offsets but documents are still renumbered without gaps. Violates: analyze keeps word positions.",
        "edits": [
            ("query_parser.py", '''@dataclass(frozen=True)
class Query:''', '''class Phrase(tuple):
    def __new__(cls, terms, offsets):
        phrase = super().__new__(cls, terms)
        phrase.offsets = tuple(offsets)
        return phrase


@dataclass(frozen=True)
class Query:'''),
            ("query_parser.py", _PHRASE_TERMS, '''    words = [t for t in tokenize(text)]
    kept = [(index, t.term) for index, t in enumerate(words) if t.term not in stopwords]
    if not kept:
        return ()
    return Phrase((term for _, term in kept), (index - kept[0][0] for index, _ in kept))
'''),
            ("query_parser.py", "from tokenizer import STOPWORDS, analyze, terms\n",
             "from tokenizer import STOPWORDS, analyze, terms, tokenize\n"),
            ("search.py", _IN_FIELD, '''        offsets = getattr(phrase, "offsets", tuple(range(len(phrase))))
        wanted = list(zip(offsets[1:], (set(plist.positions(doc_id)) for plist in lists[1:])))
        return any(all(start + offset in positions for offset, positions in wanted)
                   for start in lists[0].positions(doc_id))
'''),
        ],
    },
    {
        "name": "partial-offsets-from-first-word",
        "kind": "partial",
        "intent": "Measures offsets from the first word of the phrase, even a stopword. Violates: leading stopwords are ignored.",
        "edits": [
            ("tokenizer.py", _ANALYZE, _ANALYZE_KEEP),
            ("query_parser.py", '''@dataclass(frozen=True)
class Query:''', '''class Phrase(tuple):
    def __new__(cls, terms, offsets):
        phrase = super().__new__(cls, terms)
        phrase.offsets = tuple(offsets)
        return phrase


@dataclass(frozen=True)
class Query:'''),
            ("query_parser.py", _PHRASE_TERMS, '''    tokens = analyze(text, stopwords)
    return Phrase((t.term for t in tokens), (t.position for t in tokens)) if tokens else ()
'''),
            ("search.py", _IN_FIELD, '''        offsets = getattr(phrase, "offsets", tuple(range(len(phrase))))
        sets = [set(plist.positions(doc_id)) for plist in lists]
        return any(all(start + offset in positions for offset, positions in zip(offsets, sets))
                   for start in sets[0])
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
        "name": 'alt-independent-phrase-tuple',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): analyze keeps tokenize positions; query phrases are a Phrase tuple subclass carrying word offsets relative to the first kept term, so describe/score_terms/reasons see plain term tuples unchanged while the searcher checks start + offset per term.',
        "edits": [
            ('query_parser.py',
             '* ``"several words"`` - a phrase: the terms must appear next to each other in one field;\n',
             '* ``"several words"`` - a phrase: in one field, the non-stopword terms must appear at the\n  same word distances from each other as in the phrase (any word may fill a stopword\'s place);\n'),
            ('query_parser.py',
             'from tokenizer import STOPWORDS, analyze, terms\n\n',
             'from tokenizer import STOPWORDS, analyze, terms\n\n\nclass Phrase(tuple):\n    """The non-stopword terms of a quoted phrase, as a tuple of terms (so it reads, prints\n    and compares like one), plus ``offsets``: each term\'s word distance from the first."""\n\n    def __new__(cls, terms, offsets=None):\n        phrase = super().__new__(cls, terms)\n        phrase.offsets = tuple(range(len(phrase))) if offsets is None else tuple(offsets)\n        if len(phrase.offsets) != len(phrase):\n            raise ValueError("one offset per phrase term")\n        return phrase\n\n'),
            ('query_parser.py',
             '    """The terms of a quoted phrase."""\n    return tuple(token.term for token in analyze(text, stopwords))\n',
             '    """The terms of a quoted phrase (a ``Phrase`` that also knows their word offsets)."""\n    tokens = analyze(text, stopwords)\n    first = tokens[0].position if tokens else 0\n    return Phrase([token.term for token in tokens], [token.position - first for token in tokens])\n'),
            ('search.py',
             '        others = [set(plist.positions(doc_id)) for plist in lists[1:]]\n        return any(all(start + offset in positions for offset, positions in enumerate(others, start=1))\n',
             '        offsets = getattr(phrase, "offsets", tuple(range(len(phrase))))\n        others = [(offset, set(plist.positions(doc_id))) for offset, plist in zip(offsets[1:], lists[1:])]\n        return any(all(start + offset in positions for offset, positions in others)\n'),
            ('tokenizer.py',
             'original text. ``analyze`` drops stopwords and numbers the remaining tokens 0, 1, 2, ...\nThe length of a field is the number of tokens ``analyze`` returns.\n',
             'original text. ``analyze`` drops stopwords; the remaining tokens keep their word positions,\nso the gaps where stopwords were stay visible to phrase matching. The length of a field is\nthe number of tokens ``analyze`` returns.\n'),
            ('tokenizer.py',
             'from dataclasses import dataclass, replace\n',
             'from dataclasses import dataclass\n'),
            ('tokenizer.py',
             '    """Tokens without stopwords."""\n    kept = [token for token in tokenize(text) if token.term not in stopwords]\n    return [replace(token, position=index) for index, token in enumerate(kept)]\n',
             '    """Tokens without stopwords, each keeping its ``tokenize`` position."""\n    return [token for token in tokenize(text) if token.term not in stopwords]\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
