import unittest

from importer import import_text
from report import Report
from schema import CONTACTS
from csvparse import Row
from validate import Issue, validate_row

TEXT = ("name,email,age,country\n"
        ",ann@x.de,abc,FR\n"
        "Bob,,12,DE\n"
        "Cy,c@x.de,5,AT\n")


class AllIssues(unittest.TestCase):
    def test_every_issue_of_a_row_is_reported(self):
        report, sink = import_text(TEXT)
        self.assertEqual((report.accepted, report.invalid), (1, 2))
        self.assertEqual(len(report.issues), 4)
        self.assertEqual([(i.line, i.column) for i in report.sorted_issues()],
                         [(2, "name"), (2, "age"), (2, "country"), (3, "email")])
        self.assertTrue(report.consistent())

    def test_text_follows_schema_order(self):
        report, _ = import_text(TEXT)
        self.assertEqual(report.to_text().splitlines()[1:4], [
            "line 2, name: required value missing",
            "line 2, age: not an integer",
            "line 2, country: not one of DE, AT, CH",
        ])

    def test_report_columns(self):
        report = Report(columns=("name", "age"))
        report.add_invalid([Issue(4, "age", "x"), Issue(4, "name", "y"), Issue(4, None, "z"), Issue(3, "age", "w")])
        self.assertEqual(report.invalid, 1)
        self.assertEqual([(i.line, i.column) for i in report.sorted_issues()],
                         [(3, "age"), (4, None), (4, "name"), (4, "age")])

    def test_validate_row_returns_all(self):
        mapping = CONTACTS.map_header(Row(1, ["name", "email", "age"]))
        record, issues = validate_row(CONTACTS, mapping, Row(9, ["", "", "x"]))
        self.assertIsNone(record)
        self.assertEqual([i.column for i in issues], ["name", "email", "age"])


if __name__ == "__main__":
    unittest.main()
