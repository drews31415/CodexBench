import unittest

from engine import SearchEngine
from index_errors import DocumentError


def engine_with_docs():
    engine = SearchEngine()
    engine.add("b", title="Banana bread", body="Bake the bread for an hour.")
    engine.add("a", title="Apple pie", body="Bake the pie with apples.")
    return engine


class ExistingBehaviour(unittest.TestCase):
    def test_add_and_search(self):
        engine = engine_with_docs()
        results = engine.search("bake")
        self.assertEqual(results.total, 2)
        self.assertEqual(engine.stats(), {"documents": 2, "fields": {
            "title": {"terms": 4, "avg_length": 2.0}, "body": {"terms": 5, "avg_length": 3.0}}})
        with self.assertRaises(DocumentError):
            engine.add("a", title="again")

    def test_unknown_ids(self):
        engine = engine_with_docs()
        before = engine.stats()
        with self.assertRaises(DocumentError):
            engine.remove("zz")
        with self.assertRaises(DocumentError):
            engine.update("zz", title="new")
        self.assertEqual(engine.stats(), before)

    def test_store_order_and_lengths(self):
        engine = engine_with_docs()
        engine.update("b", title="Brown bread")
        self.assertEqual(engine.index.docs.ids(), ["b", "a"])
        self.assertEqual(engine.index.length("body", "b"), 0)
        self.assertEqual(engine.index.length("title", "b"), 2)


if __name__ == "__main__":
    unittest.main()
