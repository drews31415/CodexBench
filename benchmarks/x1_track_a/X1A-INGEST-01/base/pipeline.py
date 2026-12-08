"""The ingestion pipeline: parse, map the header, then per data row check for duplicates,
validate, normalize, apply record rules and buffer; full buffers are written to the sink in
batches.
"""

from csvparse import parse_csv, split_header
from dedupe import Deduplicator
from normalize import normalize_record
from report import Report
from rules import apply_rules
from validate import Issue, cell, row_width_issue, validate_row


class Pipeline:
    def __init__(self, schema, sink, batch_size: int = 100, delimiter: str = ",", rules=()):
        if not isinstance(batch_size, int) or batch_size <= 0:
            raise ValueError("batch_size must be a positive integer")
        self.schema = schema
        self.sink = sink
        self.batch_size = batch_size
        self.delimiter = delimiter
        self.rules = tuple(rules)

    def run(self, text: str) -> Report:
        report = Report()
        header, rows = split_header(parse_csv(text, self.delimiter))
        if header is None:
            return report
        mapping = self.schema.map_header(header)
        dedupe = Deduplicator(self.schema.key)
        batch: list[dict] = []
        for row in rows:
            report.total_rows += 1
            raw = {name: cell(row, mapping, name) for name in mapping}
            first = dedupe.check(raw, row.line_no)
            if first is not None:
                report.add_duplicate(row.line_no, first)
                continue
            width = row_width_issue(row, header)
            if width is not None:
                report.add_invalid([width])
                continue
            record, issues = validate_row(self.schema, mapping, row)
            if issues:
                report.add_invalid(issues)
                continue
            record = normalize_record(self.schema, record)
            broken = apply_rules(self.rules, record)
            if broken:
                report.add_invalid([Issue(row.line_no, column, message) for column, message in broken])
                continue
            batch.append(record)
            if len(batch) >= self.batch_size:
                self._flush(batch, report)
                batch = []
        if batch:
            self._flush(batch, report)
        return report

    def _flush(self, batch: list[dict], report: Report) -> None:
        self.sink.write_batch(batch)
        report.accepted += len(batch)

    def preview(self, text: str, limit: int = 5) -> list[tuple[int, dict | None, list]]:
        """Validate and normalize the first ``limit`` data rows without writing anything.

        Returns ``(line, record or None, issues)`` per row. Duplicates are not checked.
        """
        header, rows = split_header(parse_csv(text, self.delimiter))
        if header is None:
            return []
        mapping = self.schema.map_header(header)
        result = []
        for row in rows[:limit]:
            record, issues = validate_row(self.schema, mapping, row)
            result.append((row.line_no, normalize_record(self.schema, record) if record else None, issues))
        return result
