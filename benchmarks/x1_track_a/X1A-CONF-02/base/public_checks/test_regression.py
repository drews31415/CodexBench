import unittest

from conf_errors import InterpolationError
from conf_schema import Field, Schema
from config import Config
from interpolate import dependents, expand, interpolate, references


class ExistingBehaviour(unittest.TestCase):
    def test_single_level(self):
        tree, refs = interpolate({"a": "x", "b": "${a}-${flag}", "flag": True, "list": ["${a}", 1]})
        self.assertEqual(tree, {"a": "x", "b": "x-True", "flag": True, "list": ["x", 1]})
        self.assertEqual(refs, {"b": ["a", "flag"], "list.0": ["a"]})
        self.assertEqual(dependents(refs, "a"), ["b", "list.0"])
        self.assertEqual(references("${a} and ${ b }"), ["a", "b"])
        self.assertEqual(expand("${n}", {"n": 2}), 2)

    def test_missing_reference(self):
        with self.assertRaises(InterpolationError) as caught:
            interpolate({"a": "${nope}"})
        self.assertEqual(str(caught.exception), "unknown reference ${nope}")

    def test_schema_after_interpolation(self):
        schema = Schema([Field("port", "int"), Field("alias", "int")])
        config = Config.load([("base", {"port": 1, "alias": "${port}"})], schema=schema)
        self.assertEqual(config.get("alias"), 1)


if __name__ == "__main__":
    unittest.main()
