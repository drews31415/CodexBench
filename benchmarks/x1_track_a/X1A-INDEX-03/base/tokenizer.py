"""Tokenizer and analyzer.

``tokenize`` splits text into words (``textnorm.WORD``); each token keeps its folded term,
its position (0, 1, 2, ... over the words of the text) and its character offsets in the
original text. ``analyze`` drops stopwords and numbers the remaining tokens 0, 1, 2, ...
The length of a field is the number of tokens ``analyze`` returns.
"""

from dataclasses import dataclass, replace

from textnorm import WORD, fold

STOPWORDS = frozenset("a an and are as at be by for from in is it of on or the to with".split())


@dataclass(frozen=True)
class Token:
    term: str
    position: int
    start: int
    end: int


def tokenize(text: str) -> list[Token]:
    return [Token(fold(match.group()), index, match.start(), match.end())
            for index, match in enumerate(WORD.finditer(text or ""))]


def analyze(text: str, stopwords=STOPWORDS) -> list[Token]:
    """Tokens without stopwords."""
    kept = [token for token in tokenize(text) if token.term not in stopwords]
    return [replace(token, position=index) for index, token in enumerate(kept)]


def terms(text: str, stopwords=STOPWORDS) -> list[str]:
    return [token.term for token in analyze(text, stopwords)]


def shingles(text: str, size: int = 2, stopwords=STOPWORDS) -> list[str]:
    """Runs of ``size`` consecutive analyzed terms, joined by spaces."""
    words = terms(text, stopwords)
    return [" ".join(words[index:index + size]) for index in range(len(words) - size + 1)]


def term_counts(text: str, stopwords=STOPWORDS) -> dict[str, int]:
    """How often each term occurs, by term."""
    counts: dict[str, int] = {}
    for term in terms(text, stopwords):
        counts[term] = counts.get(term, 0) + 1
    return dict(sorted(counts.items()))
