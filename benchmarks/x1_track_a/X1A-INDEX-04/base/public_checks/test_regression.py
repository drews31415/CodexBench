import unittest

from engine import SearchEngine
from scoring import DEFAULT_BOOSTS, bm25, idf


class ExistingBehaviour(unittest.TestCase):
    def test_default_ranking(self):
        search = SearchEngine()
        search.add("x", title="Garden tools", body="Tools for the garden shed")
        search.add("y", title="Kitchen", body="Garden herbs in the kitchen")
        results = search.search("garden")
        self.assertEqual(results.to_dict(places=3), {"total": 2, "page": 1, "size": 10, "pages": 1,
                                                     "hits": [{"id": "x", "score": 1.402}, {"id": "y", "score": 0.182}]})
        self.assertEqual(search.searcher.count("garden -herbs"), 1)

    def test_scoring_helpers(self):
        self.assertEqual(DEFAULT_BOOSTS, {"title": 2.0, "body": 1.0})
        self.assertAlmostEqual(idf(10, 2), 1.4816, places=4)
        self.assertAlmostEqual(bm25(2, 2, 10, 4, 5.0), 2.1586, places=4)
        self.assertEqual(bm25(0, 2, 10, 4, 5.0), 0.0)


if __name__ == "__main__":
    unittest.main()
