import unittest

from csvparse import Row, parse_csv
from export import to_csv
from importer import import_text
from ingest_errors import ParseError
from textutil import logical_lines

TEXT = ('name,email,note\n'
        '"Ann\nSmith",ann@x.de,"line1\r\n\r\n# not a comment\n""quoted"""\n'
        'Bob,bob@x.de,plain\n')


class MultiLineRecords(unittest.TestCase):
    def test_logical_lines_join_open_quotes(self):
        self.assertEqual(list(logical_lines(TEXT)), [
            (1, "name,email,note"),
            (2, '"Ann\nSmith",ann@x.de,"line1\n\n# not a comment\n""quoted"""'),
            (7, "Bob,bob@x.de,plain"),
        ])

    def test_rows_keep_newlines_and_start_lines(self):
        rows = parse_csv(TEXT)
        self.assertEqual(rows[1], Row(2, ("Ann\nSmith", "ann@x.de", 'line1\n\n# not a comment\n"quoted"')))
        self.assertEqual(rows[2], Row(7, ("Bob", "bob@x.de", "plain")))

    def test_unterminated_quote_reports_start_line(self):
        with self.assertRaises(ParseError) as caught:
            parse_csv('a,b\n1,"open\n2,3\n')
        self.assertEqual(caught.exception.line, 2)

    def test_report_lines_and_round_trip(self):
        text = 'name,email,age\n"Ann\nSmith",ann@x.de,30\nBob,bob@x.de,old\n"Cy\n",ann@x.de,5\n'
        report, sink = import_text(text)
        self.assertEqual([(i.line, i.column) for i in report.issues], [(4, "age")])
        self.assertEqual(report.duplicate_lines, [(5, 2)])
        self.assertEqual(sink.records[0]["name"], "Ann Smith")
        back = parse_csv(to_csv([{"a": "x\ny", "b": 'say "hi"'}], ["a", "b"]))
        self.assertEqual(back[1].fields, ("x\ny", 'say "hi"'))


if __name__ == "__main__":
    unittest.main()
