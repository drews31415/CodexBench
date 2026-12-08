import unittest

from docstore import Document
from highlight import highlight, highlight_fields, matched_terms, snippet
from textnorm import collapse, shorten, word_spans


class ExistingBehaviour(unittest.TestCase):
    def test_ascii_highlight(self):
        self.assertEqual(highlight("Search the index, indexes", ["search", "INDEX"]), "[Search] the [index], indexes")
        self.assertEqual(highlight("a-b c", ["b"], markers=("<", ">")), "a-<b> c")
        self.assertEqual(matched_terms("Index of all", ["Index", "zzz"]), ["Index"])

    def test_snippet_cuts(self):
        text = "one two three four five six seven eight nine ten eleven twelve thirteen target fourteen"
        self.assertEqual(snippet(text, ["target"], width=30), "...thirteen [target] fourteen")
        self.assertEqual(snippet("no match here", ["zzz"], width=8), "no match...")

    def test_fields_and_helpers(self):
        doc = Document("x", {"title": "Index", "body": "nothing"})
        self.assertEqual(highlight_fields(doc, ["index"], ("title", "body")), {"title": "[Index]"})
        self.assertEqual(word_spans("ab, cd"), [(0, 2), (4, 6)])
        self.assertEqual(collapse("  a \n b "), "a b")
        self.assertEqual(shorten("abcdefgh", 6), "abc...")


if __name__ == "__main__":
    unittest.main()
