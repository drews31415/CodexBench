import unittest

from config import Config
from conf_schema import Field, Schema
from layers import Layer, LayerStack, merge

NAMED = """name = "a"
port = 1
"""


class ExistingBehaviour(unittest.TestCase):
    def test_plain_merge(self):
        base = {"a": {"x": 1, "y": [1, 2]}, "b": 1}
        over = {"a": {"y": [3], "z": None}, "b": {"c": 2}}
        self.assertEqual(merge(base, over), {"a": {"x": 1, "y": [3], "z": None}, "b": {"c": 2}})
        self.assertEqual(base, {"a": {"x": 1, "y": [1, 2]}, "b": 1})

    def test_stack(self):
        stack = LayerStack([Layer("one", {"a": 1}), Layer("two", {"a": 2})])
        self.assertEqual(stack.resolve(), {"a": 2})
        with self.assertRaises(ValueError):
            stack.add(Layer("one"))
        stack.remove("two")
        self.assertEqual(stack.names(), ["one"])

    def test_origins_and_report(self):
        schema = Schema([Field("debug", "bool", default=False)])
        config = Config.load([("base", NAMED), ("prod", "port = 2")],
                             env={"APP__NAME": "b"}, schema=schema)
        self.assertEqual([config.origin(p) for p in ("name", "port", "debug")], ["env", "prod", None])
        self.assertEqual(config.report(), ["debug = false  (default)", 'name = "b"  (env)', "port = 2  (prod)"])


if __name__ == "__main__":
    unittest.main()
