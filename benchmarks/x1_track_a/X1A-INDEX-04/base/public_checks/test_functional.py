import unittest

from engine import SearchEngine


def engine():
    search = SearchEngine()
    search.add("b", title="Python guide", body="Learn python")
    search.add("c", title="Snakes", body="python python python")
    search.add("a", title="Python guide", body="Learn python")
    return search


class BoostsAndPaging(unittest.TestCase):
    def test_ties_break_by_id(self):
        self.assertEqual(engine().search("python").ids(), ["a", "b", "c"])

    def test_boosts_are_used(self):
        search = engine()
        self.assertEqual(search.search("python", boosts={"title": 0, "body": 1}).ids(), ["c", "a", "b"])
        self.assertEqual(search.search("python", boosts={"title": 5}).ids(), ["a", "b", "c"])
        with self.assertRaises(ValueError):
            search.search("python", boosts={"title": -1})

    def test_explain_matches_score(self):
        search = engine()
        boosts = {"title": 0.5, "body": 3}
        hit = search.search("python", boosts=boosts).hits[0]
        details = search.explain("python", hit.doc_id, boosts)
        self.assertAlmostEqual(sum(field["total"] for field in details.values()), hit.score, places=5)

    def test_pages(self):
        search = engine()
        full = search.search("python").ids()
        pages = [search.search("python", page=page, size=2) for page in (1, 2, 3)]
        self.assertEqual(pages[0].ids() + pages[1].ids(), full)
        self.assertEqual((pages[2].total, pages[2].ids()), (3, []))
        for page, size in ((0, 2), (1, 0), (1, 1.5)):
            with self.assertRaises(ValueError):
                search.search("python", page=page, size=size)


if __name__ == "__main__":
    unittest.main()
