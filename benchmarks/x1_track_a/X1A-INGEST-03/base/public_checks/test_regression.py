import unittest

from importer import import_many, import_text
from report import Report
from validate import Issue


class ExistingBehaviour(unittest.TestCase):
    def test_single_issue_rows(self):
        report, sink = import_text("name,email,age\nAnn,a@x.de,3\nBob,b@x.de,x\nCy,c@x.de,4,9\n")
        self.assertEqual(report.summary(), {"total_rows": 3, "accepted": 1, "invalid": 2, "duplicates": 0,
                                            "rejected": 0, "issues": 2})
        self.assertEqual(report.to_text().splitlines()[1:], [
            "line 3, age: not an integer",
            "line 4: 4 cells but the header has 3",
        ])
        self.assertEqual(report.by_column(), {"age": 1, None: 1})

    def test_default_ordering_is_by_name(self):
        report = Report()
        report.add_invalid([Issue(2, "zeta", "a"), Issue(2, "alpha", "b")])
        report.add_invalid([Issue(1, "m", "c")])
        self.assertEqual([(i.line, i.column) for i in report.sorted_issues()], [(1, "m"), (2, "alpha"), (2, "zeta")])

    def test_import_many_totals(self):
        result = import_many(["name,email\nAnn,a@x.de\n", "name,email\nBob,\n"])
        self.assertEqual(result["totals"], {"total_rows": 2, "accepted": 1, "invalid": 1, "duplicates": 0,
                                            "rejected": 0, "issues": 1})

    def test_valid_rows_unchanged(self):
        report, sink = import_text("name,email,age,subscribed\n Ann  Lee ,A@X.de , 7,yes\n")
        self.assertEqual(sink.records, [{"name": "Ann Lee", "email": "a@x.de", "age": 7, "country": None,
                                         "phone": None, "subscribed": True, "joined": None}])


if __name__ == "__main__":
    unittest.main()
