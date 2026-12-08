"""Query syntax.

A query is a list of parts separated by whitespace:

* ``word`` - every document must contain the word's term in some field;
* ``"several words"`` - a phrase: the terms must appear next to each other in one field;
* ``-word`` - documents containing the term in any field are excluded;
* ``field:word`` - the term must appear in that field.

Words are analyzed like document text, so stopwords drop out. A query needs at least one
positive part left after analysis.
"""

from dataclasses import dataclass

from index_errors import QueryError
from tokenizer import STOPWORDS, analyze, terms


@dataclass(frozen=True)
class Query:
    terms: tuple = ()
    phrases: tuple = ()
    excluded: tuple = ()
    fielded: tuple = ()

    def score_terms(self) -> list[str]:
        """Every positive term, in query order, each once."""
        found: list[str] = []
        for term in list(self.terms) + [t for phrase in self.phrases for t in phrase] + [t for _, t in self.fielded]:
            if term not in found:
                found.append(term)
        return found

    def is_empty(self) -> bool:
        return not (self.terms or self.phrases or self.fielded)


def describe(query: Query) -> str:
    """A canonical text form: terms, then phrases, then field terms, then exclusions."""
    parts = list(query.terms)
    parts.extend('"' + " ".join(phrase) + '"' for phrase in query.phrases)
    parts.extend(f"{name}:{term}" for name, term in query.fielded)
    parts.extend(f"-{term}" for term in query.excluded)
    return " ".join(parts)


def split_query(text: str) -> list[tuple[str, str]]:
    """``(kind, text)`` parts where kind is ``word`` or ``phrase``."""
    parts: list[tuple[str, str]] = []
    current: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            end = text.find('"', index + 1)
            if end < 0:
                raise QueryError("unclosed quote")
            if current:
                parts.append(("word", "".join(current)))
                current = []
            parts.append(("phrase", text[index + 1:end]))
            index = end + 1
            continue
        if char.isspace():
            if current:
                parts.append(("word", "".join(current)))
                current = []
        else:
            current.append(char)
        index += 1
    if current:
        parts.append(("word", "".join(current)))
    return parts


def phrase_terms(text: str, stopwords=STOPWORDS) -> tuple:
    """The terms of a quoted phrase."""
    return tuple(token.term for token in analyze(text, stopwords))


def parse_query(text: str, stopwords=STOPWORDS) -> Query:
    required: list[str] = []
    phrases: list[tuple] = []
    excluded: list[str] = []
    fielded: list[tuple[str, str]] = []
    for kind, part in split_query(text or ""):
        if kind == "phrase":
            phrase = phrase_terms(part, stopwords)
            if len(phrase) == 1:
                required.append(phrase[0])
            elif phrase:
                phrases.append(phrase)
        elif part.startswith("-") and len(part) > 1:
            excluded.extend(terms(part[1:], stopwords))
        elif ":" in part.strip(":"):
            name, _, word = part.partition(":")
            fielded.extend((name.lower(), term) for term in terms(word, stopwords))
        else:
            required.extend(terms(part, stopwords))
    query = Query(tuple(required), tuple(phrases), tuple(excluded), tuple(fielded))
    if query.is_empty():
        raise QueryError(f"empty query: {text!r}")
    return query
