"""Snapshots: dump an index's documents to plain data and rebuild an index from them.

``rebuild`` makes a fresh index with the same fields, stopwords and documents (in store
order). ``consistency_problems`` compares an index with its rebuild; an index that has seen
any sequence of adds, updates and removals should have none.
"""

from docstore import Document
from index import InvertedIndex

FORMAT = "search-snapshot/1"


def dump(index) -> dict:
    return {
        "format": FORMAT,
        "fields": list(index.fields),
        "stopwords": sorted(index.stopwords),
        "documents": [{"id": doc.doc_id, "fields": dict(sorted(doc.fields.items()))} for doc in index.docs.all()],
    }


def load(data: dict) -> InvertedIndex:
    if data.get("format") != FORMAT:
        raise ValueError(f"unknown snapshot format: {data.get('format')!r}")
    index = InvertedIndex(tuple(data["fields"]), frozenset(data["stopwords"]))
    for item in data["documents"]:
        index.add(Document(item["id"], dict(item["fields"])))
    return index


def rebuild(index) -> InvertedIndex:
    return load(dump(index))


def consistency_problems(index) -> list[str]:
    """Differences between ``index`` and a rebuild of it, as sorted text lines."""
    fresh = rebuild(index)
    problems: list[str] = []
    for name in index.fields:
        if index.vocabulary(name) != fresh.vocabulary(name):
            problems.append(f"{name}: vocabulary differs")
        for term in fresh.vocabulary(name):
            if index.df(name, term) != fresh.df(name, term):
                problems.append(f"{name}: df of {term} is {index.df(name, term)}, expected {fresh.df(name, term)}")
        if index.total_length[name] != fresh.total_length[name]:
            problems.append(f"{name}: total length is {index.total_length[name]}, expected {fresh.total_length[name]}")
        for doc_id in fresh.docs.ids():
            if index.length(name, doc_id) != fresh.length(name, doc_id):
                problems.append(f"{name}: length of {doc_id} differs")
    return sorted(problems)
