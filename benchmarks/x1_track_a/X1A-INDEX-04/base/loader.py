"""Load documents from a simple text format.

Documents are separated by a line holding only ``---``. Each document starts with header
lines ``name: value``; the first blank line ends the headers and the rest is the body. The
``id`` header is required; other headers become fields of the same name.
"""

from docstore import Document
from index_errors import DocumentError

SEPARATOR = "---"


def split_documents(text: str) -> list[str]:
    chunks, current = [], []
    for line in text.splitlines():
        if line.strip() == SEPARATOR:
            chunks.append("\n".join(current))
            current = []
        else:
            current.append(line)
    chunks.append("\n".join(current))
    return [chunk for chunk in chunks if chunk.strip()]


def parse_document(chunk: str, body_field: str = "body") -> Document:
    lines = chunk.strip("\n").splitlines()
    fields: dict[str, str] = {}
    doc_id = None
    index = 0
    while index < len(lines) and lines[index].strip():
        name, sep, value = lines[index].partition(":")
        if not sep:
            raise DocumentError(f"bad header line: {lines[index]!r}")
        name = name.strip().lower()
        if name == "id":
            doc_id = value.strip()
        else:
            fields[name] = value.strip()
        index += 1
    body = "\n".join(lines[index + 1:]).strip()
    if body:
        fields[body_field] = body
    if not doc_id:
        raise DocumentError("a document needs an id header")
    return Document(doc_id, fields)


def load_text(index, text: str) -> list[str]:
    """Add every document of ``text`` to ``index``; return the ids in order. Nothing is added
    when any document is invalid or already present."""
    docs = [parse_document(chunk) for chunk in split_documents(text)]
    ids = [doc.doc_id for doc in docs]
    duplicates = sorted({doc_id for doc_id in ids if ids.count(doc_id) > 1 or doc_id in index})
    if duplicates:
        raise DocumentError(f"duplicate documents: {', '.join(duplicates)}")
    for doc in docs:
        index.add(doc)
    return ids


def dump_text(index) -> str:
    """The documents of ``index`` in the loader format (store order)."""
    chunks = []
    for doc in index.docs.all():
        lines = [f"id: {doc.doc_id}"]
        lines.extend(f"{name}: {value}" for name, value in sorted(doc.fields.items()) if name != "body")
        if doc.get("body"):
            lines.extend(["", doc.get("body")])
        chunks.append("\n".join(lines))
    return f"\n{SEPARATOR}\n".join(chunks) + "\n"
