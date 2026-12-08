"""Destinations for accepted records.

A sink has ``write_batch(records)``. ``MemorySink`` keeps everything it receives.
``RejectingSink`` refuses a batch that contains a record its predicate rejects (a stand-in
for a database constraint) by raising ``SinkError``.
"""

from ingest_errors import SinkError


class MemorySink:
    def __init__(self):
        self.records: list[dict] = []
        self.batches: list[int] = []

    def write_batch(self, records: list[dict]) -> None:
        self.records.extend(dict(r) for r in records)
        self.batches.append(len(records))

    def __len__(self) -> int:
        return len(self.records)


class RejectingSink(MemorySink):
    def __init__(self, reject):
        super().__init__()
        self._reject = reject
        self.refused: list[int] = []

    def write_batch(self, records: list[dict]) -> None:
        written = 0
        for record in records:
            if self._reject(record):
                self.refused.append(len(records))
                raise SinkError(f"record refused: {record}")
            self.records.append(dict(record))
            written += 1
        self.batches.append(written)
