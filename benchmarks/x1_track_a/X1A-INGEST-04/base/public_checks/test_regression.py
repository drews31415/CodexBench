import unittest

from importer import import_text
from sinks import MemorySink, RejectingSink


class ExistingBehaviour(unittest.TestCase):
    def test_memory_sink_batches(self):
        report, sink = import_text("name,email\nA,a@x.de\nB,b@x.de\nC,c@x.de\n", batch_size=2)
        self.assertEqual(sink.batches, [2, 1])
        self.assertEqual(report.accepted, 3)

    def test_rejecting_sink_without_rejections(self):
        sink = RejectingSink(lambda record: False)
        report, _ = import_text("name,email\nA,a@x.de\nB,b@x.de\nC,c@x.de\n", sink=sink, batch_size=2)
        self.assertEqual((sink.batches, sink.refused, len(sink)), ([2, 1], [], 3))
        self.assertEqual(report.rejected, 0)

    def test_duplicates_and_invalid_rows(self):
        report, sink = import_text("name,email,age\nA,a@x.de,1\nA,a@x.de,2\nB,,3\n", sink=MemorySink())
        self.assertEqual(report.summary(), {"total_rows": 3, "accepted": 1, "invalid": 1, "duplicates": 1,
                                            "rejected": 0, "issues": 1})


if __name__ == "__main__":
    unittest.main()
