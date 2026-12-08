"""Convenience entry point: import CSV text with a named or given schema."""

from pipeline import Pipeline
from schema import SCHEMAS
from sniffing import sniff_delimiter
from sinks import MemorySink


def import_text(text: str, schema="contacts", sink=None, batch_size: int = 100, delimiter: str | None = ","):
    """Run the pipeline and return ``(report, sink)``. ``schema`` is a Schema or a preset name.

    ``delimiter=None`` guesses the delimiter with ``sniffing.sniff_delimiter``.
    """
    if delimiter is None:
        delimiter = sniff_delimiter(text)
    if isinstance(schema, str):
        try:
            schema = SCHEMAS[schema]
        except KeyError:
            raise ValueError(f"unknown schema: {schema}") from None
    sink = sink if sink is not None else MemorySink()
    report = Pipeline(schema, sink, batch_size, delimiter).run(text)
    return report, sink


def describe(schema) -> list[str]:
    """One line per field: name, kind, required flag, choices and normalizers."""
    rows = []
    for field in schema.fields:
        parts = [field.name, field.kind, "required" if field.required else "optional"]
        if field.choices:
            parts.append("choices=" + "|".join(map(str, field.choices)))
        if field.normalizers:
            parts.append("normalize=" + "+".join(field.normalizers))
        rows.append(" ".join(parts))
    return rows


def import_many(texts, schema="contacts", batch_size: int = 100) -> dict:
    """Import several texts into one sink; returns the summed counters and the sink."""
    sink = MemorySink()
    totals = {"total_rows": 0, "accepted": 0, "invalid": 0, "duplicates": 0, "rejected": 0, "issues": 0}
    for text in texts:
        report, _ = import_text(text, schema, sink, batch_size)
        for key, value in report.summary().items():
            totals[key] += value
    return {"totals": totals, "sink": sink}
