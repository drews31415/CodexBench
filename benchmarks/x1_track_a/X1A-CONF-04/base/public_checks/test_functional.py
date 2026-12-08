import unittest

from coerce import to_bool
from conf_errors import CoercionError, ConfError
from conf_schema import Field, Schema
from config import Config

SCHEMA = Schema([Field("db.port", "int"), Field("debug", "bool"), Field("servers.*.port", "int"),
                 Field("tags", "list"), Field("ratio", "float")])
TEXT = """debug = false
tags = ["a"]
[db]
port = 5432
[servers.0]
host = "a"
port = 1
[servers.1]
host = "b"
port = 2
"""


def load(env):
    return Config.load([("base", TEXT)], env=env, schema=SCHEMA)


class TypedEnvironment(unittest.TestCase):
    def test_typed_values_and_indices(self):
        config = load({"APP__DB__PORT": "6543", "APP__DEBUG": "Yes", "APP__SERVERS__1__PORT": "8080",
                       "APP__SERVERS__2__HOST": "c", "APP__TAGS": "x, y", "APP__NAME": "n", "APP__RATIO": "0.5"})
        self.assertEqual(config.get("db.port"), 6543)
        self.assertIs(config.get("debug"), True)
        self.assertEqual(config.get("servers"), [{"host": "a", "port": 1}, {"host": "b", "port": 8080}, {"host": "c"}])
        self.assertEqual((config.get("tags"), config.get("name"), config.get("ratio")), (["x", "y"], "n", 0.5))
        self.assertEqual(config.origin("servers.1.port"), "env")

    def test_numeric_order_and_bounds(self):
        env = {f"APP__ITEMS__{index}": str(index) for index in range(11)}
        self.assertEqual(load(env).get("items"), [str(index) for index in range(11)])
        with self.assertRaises(ConfError):
            load({"APP__SERVERS__5__HOST": "z"})

    def test_bad_value_names_the_variable(self):
        with self.assertRaises(CoercionError) as caught:
            load({"APP__DB__PORT": "abc"})
        self.assertIn("APP__DB__PORT", str(caught.exception))

    def test_bool_words(self):
        for text in ("1", "on", "YES", " True "):
            self.assertIs(to_bool(text), True, text)
        for text in ("0", "off", "No", "false"):
            self.assertIs(to_bool(text), False, text)
        with self.assertRaises(CoercionError):
            to_bool("maybe")


if __name__ == "__main__":
    unittest.main()
