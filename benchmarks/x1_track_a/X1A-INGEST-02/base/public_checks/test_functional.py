import unittest

from dedupe import Deduplicator
from importer import import_text

TEXT = ("name,email,age\n"
        "Ann,ann@x.de,x\n"
        "Ann,ANN@x.de ,30\n"
        "Ann B, ann@x.de,31\n"
        "Ann,Ann@X.de,30\n")


class NormalizedDuplicates(unittest.TestCase):
    def test_duplicates_use_normalized_valid_records(self):
        report, sink = import_text(TEXT)
        self.assertEqual(report.duplicate_lines, [(4, 3), (5, 3)])
        self.assertEqual((report.accepted, report.invalid, report.duplicates), (1, 1, 2))
        self.assertEqual([r["email"] for r in sink.records], ["ann@x.de"])
        self.assertTrue(report.consistent())

    def test_conflicting_duplicates_are_listed(self):
        report, _ = import_text(TEXT)
        self.assertEqual(report.conflicts, [(4, 3, ("name", "age"))])

    def test_first_record(self):
        dedupe = Deduplicator(("email",))
        self.assertIsNone(dedupe.check({"email": "a@x", "age": 1}, 2))
        self.assertEqual(dedupe.check({"email": "a@x", "age": 2}, 5), 2)
        self.assertEqual(dedupe.first_record({"email": "a@x"}), {"email": "a@x", "age": 1})
        self.assertIsNone(dedupe.first_record({"email": "b@x"}))


if __name__ == "__main__":
    unittest.main()
