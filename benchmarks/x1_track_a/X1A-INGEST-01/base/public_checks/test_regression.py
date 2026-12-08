import unittest

from csvparse import Row, parse_csv, parse_line
from sniffing import sniff_delimiter
from importer import import_text
from ingest_errors import ParseError
from textutil import count_data_lines, logical_lines, physical_lines


class SingleLineBehaviour(unittest.TestCase):
    def test_bom_crlf_comments_and_blanks(self):
        text = "\ufeffa,b\r\n\r\n  # comment\r\n1,\"x,y\"\r\n"
        self.assertEqual(parse_csv(text), [Row(1, ("a", "b")), Row(4, ("1", "x,y"))])
        self.assertEqual(list(logical_lines(text)), [(1, "a,b"), (4, '1,"x,y"')])
        self.assertEqual(physical_lines("a\r\nb\rc\n"), [(1, "a"), (2, "b"), (3, "c")])
        self.assertEqual(count_data_lines(text), 2)

    def test_quote_rules(self):
        self.assertEqual(parse_line('a,"b ""c""",d'), ["a", 'b "c"', "d"])
        self.assertEqual(parse_line('5" disk,x'), ['5" disk', "x"])
        self.assertEqual(parse_line(" a , b "), [" a ", " b "])
        with self.assertRaises(ParseError) as caught:
            parse_line('"a"b,c', line_no=9)
        self.assertEqual(caught.exception.line, 9)

    def test_other_delimiters(self):
        text = "name;email\nAnn;ann@x.de\nBob;bob@x.de\n"
        self.assertEqual(sniff_delimiter(text), ";")
        self.assertEqual(parse_csv(text, ";")[2], Row(3, ("Bob", "bob@x.de")))
        report, sink = import_text(text, delimiter=None)
        self.assertEqual(report.accepted, 2)

    def test_pipeline_line_numbers(self):
        text = "name,email,age\n\nAnn,ann@x.de,x\n# skip\nBob,bob@x.de,40\nBob2,bob@x.de,41\n"
        report, _ = import_text(text)
        self.assertEqual([(i.line, i.column) for i in report.issues], [(3, "age")])
        self.assertEqual(report.duplicate_lines, [(6, 5)])
        self.assertTrue(report.consistent())


if __name__ == "__main__":
    unittest.main()
