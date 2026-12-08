import unittest

from engine import SearchEngine
from highlight import highlight, matched_terms, snippet
from textnorm import fold


def engine():
    search = SearchEngine()
    search.add("d1", title="Caf\u00e9 culture", body="Die Stra\u00dfe und der Park")
    search.add("d2", title="Tea", body="A quiet street")
    return search


class AccentFolding(unittest.TestCase):
    def test_fold(self):
        self.assertEqual(fold("Caf\u00e9"), "cafe")
        self.assertEqual(fold("Stra\u00dfe"), "strasse")
        self.assertEqual(fold("\u00c9COLE"), "ecole")

    def test_search_ignores_accents_and_case(self):
        search = engine()
        for text in ("cafe", "CAF\u00c9", "strasse", "STRASSE"):
            self.assertEqual(search.search(text).ids(), ["d1"], text)
        self.assertEqual(search.complete("caf"), ["cafe"])

    def test_highlight_marks_original_words(self):
        self.assertEqual(highlight("Die Stra\u00dfe und STRASSE", ["strasse"]), "Die [Stra\u00dfe] und [STRASSE]")
        self.assertEqual(highlight("Stra\u00dfe, Caf\u00e9, CAFE and caf\u00e9s", ["caf\u00e9"]),
                         "Stra\u00dfe, [Caf\u00e9], [CAFE] and caf\u00e9s")
        self.assertEqual(matched_terms("Gro\u00dfe Stra\u00dfe", ["strasse", "klein"]), ["strasse"])

    def test_snippet_and_render(self):
        self.assertEqual(snippet("Wir gehen \u00fcber die Stra\u00dfe zum Caf\u00e9", ["cafe"]),
                         "Wir gehen \u00fcber die Stra\u00dfe zum [Caf\u00e9]")
        self.assertEqual(engine().render("strasse"), ["d1 (0.590): Die [Stra\u00dfe] und der Park"])


if __name__ == "__main__":
    unittest.main()
