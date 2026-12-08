import unittest

from engine import SearchEngine
from postings import Postings
from tokenizer import analyze

DOCS = {
    "d1": {"title": "Search basics", "body": "Searching with an inverted index is fast."},
    "d2": {"title": "Coffee", "body": "Coffee keeps the search team awake."},
    "d3": {"title": "Seeds", "body": "Seasonal seeds for the garden."},
}


def build(ids):
    engine = SearchEngine()
    for doc_id in ids:
        engine.add(doc_id, **DOCS[doc_id])
    return engine


class RemoveAndUpdate(unittest.TestCase):
    def test_remove_keeps_statistics(self):
        engine = build(["d1", "d2", "d3"])
        engine.remove("d3")
        self.assertEqual(engine.check(), [])
        self.assertEqual(engine.stats(), build(["d1", "d2"]).stats())
        self.assertEqual(engine.complete("se"), ["search", "searching"])
        self.assertEqual(engine.did_you_mean("seads"), None)

    def test_update_replaces_old_text(self):
        engine = build(["d1", "d2"])
        engine.update("d1", title="Tea", body="Tea for the search team.")
        self.assertEqual(engine.check(), [])
        self.assertEqual(engine.search("inverted").total, 0)
        fresh = SearchEngine()
        fresh.add("d1", title="Tea", body="Tea for the search team.")
        fresh.add("d2", **DOCS["d2"])
        self.assertEqual(engine.search("search team").to_dict(), fresh.search("search team").to_dict())

    def test_empty_posting_lists_are_dropped(self):
        postings = Postings()
        postings.add_tokens("a", analyze("red green"))
        postings.add_tokens("b", analyze("green"))
        self.assertEqual(postings.remove_doc("a"), 2)
        self.assertEqual(postings.terms(), ["green"])
        self.assertNotIn("red", postings)
        self.assertIsNone(postings.get("red"))
        self.assertEqual(len(postings), 1)


if __name__ == "__main__":
    unittest.main()
