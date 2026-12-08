import unittest

from config import Config
from conf_errors import InterpolationError

BASE = """host = "localhost"
port = 80
url = "http://${host}:${port}"
"""
PROD = """host = "prod"
"""


class InterpolateAfterMerge(unittest.TestCase):
    def test_references_see_env(self):
        config = Config.load([("base", BASE), ("prod", PROD)], env={"APP__PORT": "8080"})
        self.assertEqual(config.get("url"), "http://prod:8080")
        self.assertEqual(config.refs["url"], ["host", "port"])

    def test_transitive_references(self):
        tree = {"a": "${b}/x", "b": "${c}/y", "c": "root", "n": 5, "k": "${n}", "m": "${k}",
                "copy": "${sec}", "sec": {"v": "${c}"}}
        config = Config.load([("base", tree)])
        self.assertEqual(config.get("a"), "root/y/x")
        self.assertEqual(config.get("m"), 5)
        self.assertEqual(config.get("copy"), {"v": "root"})

    def test_cycles(self):
        with self.assertRaises(InterpolationError) as caught:
            Config.load([("base", {"a": "${b}", "b": "x${a}"})])
        self.assertIn("a -> b -> a", str(caught.exception))
        with self.assertRaises(InterpolationError) as caught:
            Config.load([("base", {"a": "${a}"})])
        self.assertIn("a -> a", str(caught.exception))

    def test_escape(self):
        config = Config.load([("base", {"s": "cost $${price}", "price": 3, "t": "$${x}"})])
        self.assertEqual(config.get("s"), "cost ${price}")
        self.assertEqual(config.get("t"), "${x}")


if __name__ == "__main__":
    unittest.main()
