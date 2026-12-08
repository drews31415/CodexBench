import unittest

from coerce import coerce, to_float, to_int, to_list
from conf_errors import CoercionError, SchemaError
from conf_schema import Field, Schema
from config import Config
from envmap import apply_env, describe_env, env_entries


class ExistingBehaviour(unittest.TestCase):
    def test_untyped_environment(self):
        env = {"APP__DB__HOST": "h", "APP__PORT": "80", "OTHER": "x"}
        self.assertEqual(apply_env({"db": {"user": "u"}}, env), {"db": {"user": "u", "host": "h"}, "port": "80"})
        self.assertEqual(env_entries(env), [(("db", "host"), "h"), (("port",), "80")])
        self.assertEqual(describe_env(env), ["APP__DB__HOST -> db.host", "APP__PORT -> port"])

    def test_conversions(self):
        self.assertEqual((to_int(" -4 "), to_float("2"), to_list(" a, b ,c")), (-4, 2.0, ["a", "b", "c"]))
        self.assertEqual(to_list(""), [])
        with self.assertRaises(CoercionError):
            to_int("1.5")
        self.assertIs(coerce("bool", "false"), False)

    def test_schema_does_not_convert(self):
        schema = Schema([Field("port", "int")])
        with self.assertRaises(SchemaError):
            Config.load([("base", {"port": "80"})], schema=schema)
        config = Config.load([("base", {"port": 1})], schema=schema)
        config.override("port", "7")
        self.assertEqual(config.get("port"), 7)


if __name__ == "__main__":
    unittest.main()
