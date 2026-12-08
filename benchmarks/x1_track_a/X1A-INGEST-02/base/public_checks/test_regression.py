import unittest

from dedupe import Deduplicator
from importer import import_many, import_text
from pipeline import Pipeline
from schema import Field, Schema
from sinks import MemorySink


class ExistingBehaviour(unittest.TestCase):
    def test_summary_and_text_format(self):
        report, _ = import_text("name,email\nAnn,a@x.de\nAnn,a@x.de\n")
        self.assertEqual(set(report.summary()), {"total_rows", "accepted", "invalid", "duplicates", "rejected", "issues"})
        self.assertEqual(report.to_text().splitlines(), [
            "total_rows=2, accepted=1, invalid=0, duplicates=1, rejected=0, issues=0",
            "line 3: duplicate of line 2",
        ])

    def test_import_many_totals(self):
        result = import_many(["name,email\nAnn,a@x.de\n", "name,email\nBob,b@x.de\nBob,b@x.de\n"])
        self.assertEqual(result["totals"], {"total_rows": 3, "accepted": 2, "invalid": 0, "duplicates": 1,
                                            "rejected": 0, "issues": 0})
        self.assertEqual(len(result["sink"]), 2)

    def test_empty_keys_never_match(self):
        schema = Schema((Field("code"), Field("v", kind="int")), key=("code",))
        sink = MemorySink()
        report = Pipeline(schema, sink).run("code,v\n,1\n,2\nA,3\nA,3\n")
        self.assertEqual((report.accepted, report.duplicates), (3, 1))
        self.assertEqual(report.duplicate_lines, [(5, 4)])

    def test_deduplicator_methods(self):
        dedupe = Deduplicator(("a", "b"))
        self.assertIsNone(dedupe.key({"a": 1, "b": None}))
        self.assertIsNone(dedupe.check({"a": 1, "b": 2}, 7))
        self.assertIsNone(dedupe.check({"a": 1, "b": 3}, 8))
        self.assertEqual(dedupe.first_line({"a": 1, "b": 2}), 7)
        self.assertEqual(dedupe.keys(), [((1, 2), 7), ((1, 3), 8)])
        self.assertTrue(dedupe.forget({"a": 1, "b": 2}))
        self.assertEqual(len(dedupe), 1)


if __name__ == "__main__":
    unittest.main()
