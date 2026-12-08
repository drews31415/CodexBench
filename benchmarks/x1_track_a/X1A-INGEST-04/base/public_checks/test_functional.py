import unittest

from importer import import_text
from ingest_errors import SinkError
from sinks import RejectingSink

TEXT = ("name,email,age\n"
        "Ann,a@x.de,30\n"
        "Bob,b@x.de,13\n"
        "Cy,c@x.de,40\n"
        "Dee,d@x.de,50\n"
        "Bob,b@x.de,13\n")


def teen(record):
    return record["age"] == 13


class BatchRetry(unittest.TestCase):
    def test_atomic_sink(self):
        sink = RejectingSink(teen)
        with self.assertRaises(SinkError):
            sink.write_batch([{"age": 1}, {"age": 13}])
        self.assertEqual((sink.records, sink.batches, sink.refused), ([], [], [2]))

    def test_other_records_are_kept(self):
        sink = RejectingSink(teen)
        report, _ = import_text(TEXT, sink=sink, batch_size=3)
        self.assertEqual([r["name"] for r in sink.records], ["Ann", "Cy", "Dee"])
        self.assertEqual(report.summary(), {"total_rows": 5, "accepted": 3, "invalid": 0, "duplicates": 1,
                                            "rejected": 1, "issues": 1})
        self.assertEqual([(i.line, i.column, i.message) for i in report.issues], [(3, None, "rejected by sink")])
        self.assertEqual(report.duplicate_lines, [(6, 3)])
        self.assertTrue(report.consistent())

    def test_retry_writes_single_records(self):
        sink = RejectingSink(teen)
        import_text(TEXT, sink=sink, batch_size=3)
        self.assertEqual(sink.batches, [1, 1, 1])
        self.assertEqual(sink.refused, [3, 1])


if __name__ == "__main__":
    unittest.main()
