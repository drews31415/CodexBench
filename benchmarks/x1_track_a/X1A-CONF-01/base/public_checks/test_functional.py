import unittest

from config import Config
from layers import merge
from loader import UNSET

BASE = """[db]
host = "h"
user = "app"
tags = ["a", "b"]
[cache]
ttl = 5
"""
PROD = """cache = !unset
[db]
user = !unset
ghost = !unset
tags = ["<<", "c"]
"""
LOCAL = """[cache]
size = 3
"""


def load():
    return Config.load([("base", BASE), ("prod", PROD), ("local", LOCAL)])


class UnsetAndAppend(unittest.TestCase):
    def test_merged_tree(self):
        self.assertEqual(load().as_dict(), {"db": {"host": "h", "tags": ["a", "b", "c"]}, "cache": {"size": 3}})
        self.assertNotIn("!unset", load().dump())

    def test_merge_rules(self):
        self.assertEqual(merge({}, {"a": UNSET, "b": {"c": UNSET}}), {"b": {}})
        self.assertEqual(merge({"l": [1]}, {"l": ["<<", 2, 3]}), {"l": [1, 2, 3]})
        self.assertEqual(merge({"l": "x"}, {"l": ["<<", 1]}), {"l": [1]})

    def test_origins(self):
        config = load()
        self.assertEqual(config.origin("db.host"), "base")
        self.assertIsNone(config.origin("db.user"))
        self.assertIsNone(config.origin("cache.ttl"))
        self.assertEqual(config.origin("db.tags"), "prod")
        self.assertEqual(config.origin("db.tags.0"), "prod")
        self.assertEqual(config.origin("cache.size"), "local")


if __name__ == "__main__":
    unittest.main()
