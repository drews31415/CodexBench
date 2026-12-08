import unittest

from engine import SearchEngine
from query_parser import describe, parse_query
from tokenizer import shingles, term_counts, tokenize


class ExistingBehaviour(unittest.TestCase):
    def setUp(self):
        self.search = SearchEngine()
        self.search.add("a", title="Index notes", body="An inverted index maps terms to documents.")
        self.search.add("b", title="Other", body="The index inverted the order.")

    def test_plain_phrases(self):
        self.assertEqual(self.search.search('"inverted index"').ids(), ["a"])
        self.assertEqual(self.search.search('"index inverted"').ids(), ["b"])
        self.assertEqual(self.search.search('"the order"').ids(), ["b"])

    def test_query_text_forms(self):
        query = parse_query('maps "state of the art" -old title:index')
        self.assertEqual(describe(query), 'maps "state art" title:index -old')
        self.assertEqual(query.score_terms(), ["maps", "state", "art", "index"])
        self.assertEqual(self.search.searcher.reasons(query, "a"), ['missing "state art"'])

    def test_tokenizer_helpers(self):
        self.assertEqual([t.position for t in tokenize("to be or not")], [0, 1, 2, 3])
        self.assertEqual(shingles("state of the art search"), ["state art", "art search"])
        self.assertEqual(term_counts("the art of the art"), {"art": 2})


if __name__ == "__main__":
    unittest.main()
