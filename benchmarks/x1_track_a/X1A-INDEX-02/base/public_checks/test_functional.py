import unittest

from engine import SearchEngine
from tokenizer import analyze


def engine():
    search = SearchEngine()
    search.add("d1", title="Survey", body="The state of the art in search")
    search.add("d2", title="Exhibit", body="A state art exhibit")
    search.add("d3", title="Notes", body="State of an art")
    return search


class PhraseGaps(unittest.TestCase):
    def test_positions_keep_gaps(self):
        self.assertEqual([(t.term, t.position) for t in analyze("the state of the art")], [("state", 1), ("art", 4)])

    def test_phrase_with_stopwords(self):
        self.assertEqual(sorted(engine().search('"state of the art"').ids()), ["d1", "d3"])

    def test_phrase_without_stopwords_needs_adjacent_words(self):
        self.assertEqual(engine().search('"state art"').ids(), ["d2"])

    def test_lengths_unchanged(self):
        search = engine()
        self.assertEqual(search.index.length("body", "d1"), 3)
        self.assertEqual(search.index.positions("body", "art", "d1"), [4])


if __name__ == "__main__":
    unittest.main()
