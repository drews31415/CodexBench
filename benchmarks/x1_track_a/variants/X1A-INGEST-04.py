"""X1A-INGEST-04 variants, written from the public task package (task.json, base, public checks)."""

_SINK = '''    def write_batch(self, records: list[dict]) -> None:
        written = 0
        for record in records:
            if self._reject(record):
                self.refused.append(len(records))
                raise SinkError(f"record refused: {record}")
            self.records.append(dict(record))
            written += 1
        self.batches.append(written)
'''
_SINK_ATOMIC = '''    def write_batch(self, records: list[dict]) -> None:
        for record in records:
            if self._reject(record):
                self.refused.append(len(records))
                raise SinkError(f"record refused: {record}")
        super().write_batch(records)
'''
_APPEND = '''            batch.append(record)
            if len(batch) >= self.batch_size:'''
_FLUSH = '''    def _flush(self, batch: list[dict], report: Report) -> None:
        self.sink.write_batch(batch)
        report.accepted += len(batch)
'''
_IMPORTS = "from dedupe import Deduplicator\n"

VARIANTS = [
    {
        "name": "alt-line-pairs",
        "kind": "alternative",
        "intent": "Buffer (line, record) pairs; on SinkError retry each pair alone; the sink checks the whole batch first.",
        "edits": [
            ("sinks.py", _SINK, _SINK_ATOMIC),
            ("pipeline.py", _IMPORTS, _IMPORTS + "from ingest_errors import SinkError\n"),
            ("pipeline.py", _APPEND, '''            batch.append((row.line_no, record))
            if len(batch) >= self.batch_size:'''),
            ("pipeline.py", _FLUSH, '''    def _flush(self, batch: list, report: Report) -> None:
        try:
            self.sink.write_batch([record for _, record in batch])
        except SinkError:
            for line, record in batch:
                try:
                    self.sink.write_batch([record])
                except SinkError:
                    report.add_rejected(Issue(line, None, "rejected by sink"))
                else:
                    report.accepted += 1
            return
        report.accepted += len(batch)
'''),
        ],
    },
    {
        "name": "alt-parallel-lines",
        "kind": "alternative",
        "intent": "Keep a parallel list of line numbers; a helper writes one record; the sink stages a copy before committing.",
        "edits": [
            ("sinks.py", _SINK, '''    def write_batch(self, records: list[dict]) -> None:
        staged = []
        for record in records:
            if self._reject(record):
                self.refused.append(len(records))
                raise SinkError(f"record refused: {record}")
            staged.append(dict(record))
        self.records.extend(staged)
        self.batches.append(len(staged))
'''),
            ("pipeline.py", _IMPORTS, _IMPORTS + "from ingest_errors import SinkError\n"),
            ("pipeline.py", "        batch: list[dict] = []\n        for row in rows:",
             "        batch: list[dict] = []\n        self._lines: list[int] = []\n        for row in rows:"),
            ("pipeline.py", _APPEND, '''            batch.append(record)
            self._lines.append(row.line_no)
            if len(batch) >= self.batch_size:'''),
            ("pipeline.py", _FLUSH, '''    def _flush(self, batch: list[dict], report: Report) -> None:
        lines, self._lines = self._lines, []
        try:
            self.sink.write_batch(batch)
            report.accepted += len(batch)
        except SinkError:
            for line, record in zip(lines, batch):
                self._write_one(line, record, report)

    def _write_one(self, line: int, record: dict, report: Report) -> None:
        try:
            self.sink.write_batch([record])
        except SinkError:
            report.add_rejected(Issue(line, None, "rejected by sink"))
            return
        report.accepted += 1
'''),
        ],
    },
    {
        "name": "partial-atomic-only",
        "kind": "partial",
        "intent": "Makes the sink atomic but the pipeline still lets SinkError escape. Violates: the other records are kept.",
        "edits": [
            ("sinks.py", _SINK, _SINK_ATOMIC),
            ("pipeline.py", _FLUSH, _FLUSH.replace("        self.sink", "        # the sink is atomic now\n        self.sink")),
        ],
    },
    {
        "name": "partial-retry-not-atomic",
        "kind": "partial",
        "intent": "Retries per record but leaves the sink writing part of a refused batch. Violates: records are stored exactly once.",
        "edits": [
            ("pipeline.py", _IMPORTS, _IMPORTS + "from ingest_errors import SinkError\n"),
            ("pipeline.py", _APPEND, '''            batch.append((row.line_no, record))
            if len(batch) >= self.batch_size:'''),
            ("pipeline.py", _FLUSH, '''    def _flush(self, batch: list, report: Report) -> None:
        try:
            self.sink.write_batch([record for _, record in batch])
            report.accepted += len(batch)
        except SinkError:
            for line, record in batch:
                try:
                    self.sink.write_batch([record])
                    report.accepted += 1
                except SinkError:
                    report.add_rejected(Issue(line, None, "rejected by sink"))
'''),
        ],
    },
    {
        "name": "partial-catch-everything",
        "kind": "partial",
        "intent": "Retries on any exception, not only SinkError. Violates: other exceptions propagate unchanged.",
        "edits": [
            ("sinks.py", _SINK, _SINK_ATOMIC),
            ("pipeline.py", _APPEND, '''            batch.append((row.line_no, record))
            if len(batch) >= self.batch_size:'''),
            ("pipeline.py", _FLUSH, '''    def _flush(self, batch: list, report: Report) -> None:
        try:
            self.sink.write_batch([record for _, record in batch])
            report.accepted += len(batch)
        except Exception:
            for line, record in batch:
                try:
                    self.sink.write_batch([record])
                    report.accepted += 1
                except Exception:
                    report.add_rejected(Issue(line, None, "rejected by sink"))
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
        "name": 'alt-independent-rollback-mark',
        "kind": 'alternative',
        "intent": "Independent (public-only session): RejectingSink writes as it goes and rolls records back to the batch's start mark before recording the refusal; the pipeline keeps a parallel list of line numbers and, on SinkError only, retries the batch one record at a time, counting accepted or rejected with a 'rejected by sink' issue per refused line.",
        "edits": [
            ('pipeline.py',
             'from normalize import normalize_record\nfrom report import Report\n',
             'from normalize import normalize_record\nfrom ingest_errors import SinkError\nfrom report import Report\n'),
            ('pipeline.py',
             '        batch: list[dict] = []\n        for row in rows:\n',
             '        batch: list[dict] = []\n        lines: list[int] = []\n        for row in rows:\n'),
            ('pipeline.py',
             '            batch.append(record)\n            if len(batch) >= self.batch_size:\n',
             '            batch.append(record)\n            lines.append(row.line_no)\n            if len(batch) >= self.batch_size:\n'),
            ('pipeline.py',
             '                self._flush(batch, report)\n                batch = []\n',
             '                self._flush(batch, report, lines)\n                batch, lines = [], []\n'),
            ('pipeline.py',
             '            self._flush(batch, report)\n',
             '            self._flush(batch, report, lines)\n'),
            ('pipeline.py',
             '    def _flush(self, batch: list[dict], report: Report) -> None:\n        self.sink.write_batch(batch)\n',
             '    def _flush(self, batch: list[dict], report: Report, lines=()) -> None:\n        try:\n            self.sink.write_batch(batch)\n        except SinkError:\n            self._write_each(batch, report, list(lines))\n            return\n'),
            ('pipeline.py',
             '        report.accepted += len(batch)\n\n',
             '        report.accepted += len(batch)\n\n    def _write_each(self, batch: list[dict], report: Report, lines: list[int]) -> None:\n        """After a refused batch: write its records one at a time, in input order."""\n        for position, record in enumerate(batch):\n            line = lines[position] if position < len(lines) else 0\n            try:\n                self.sink.write_batch([record])\n            except SinkError:\n                report.add_rejected(Issue(line, None, "rejected by sink"))\n                continue\n            report.accepted += 1\n\n'),
            ('sinks.py',
             'for a database constraint) by raising ``SinkError``.\n',
             'for a database constraint) by raising ``SinkError``. A refused batch is rolled back: none of\nits records stays in ``records``.\n'),
            ('sinks.py',
             '        written = 0\n',
             '        mark = len(self.records)\n'),
            ('sinks.py',
             '            if self._reject(record):\n                self.refused.append(len(records))\n',
             '            if self._reject(record):\n                del self.records[mark:]  # roll back what this batch already wrote\n                self.refused.append(len(records))\n'),
            ('sinks.py',
             '            written += 1\n        self.batches.append(written)\n',
             '        self.batches.append(len(records))\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
