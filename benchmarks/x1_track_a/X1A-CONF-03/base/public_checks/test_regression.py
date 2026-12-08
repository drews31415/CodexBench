import unittest

from conf_schema import Field, Schema
from config import Config
from diff import diff, summary, to_lines
from redact import MASK, is_secret_key, redact, secret_paths


class ExistingBehaviour(unittest.TestCase):
    def test_named_and_schema_secrets(self):
        tree = {"db": {"db_password": "a", "host": "h"}, "pin": "1234", "servers": [{"api_key": "k"}]}
        schema = Schema([Field("pin", secret=True)])
        self.assertEqual(sorted(secret_paths(tree, schema)), ["db.db_password", "pin", "servers.0.api_key"])
        self.assertTrue(is_secret_key("GitHub_Token"))
        self.assertFalse(is_secret_key("tokens"))
        self.assertEqual(redact(tree, {"pin"})["pin"], MASK)

    def test_plain_diff(self):
        changes = diff({"a": 1, "b": {"c": 2}}, {"a": 1.0, "b": {"d": 3}})
        self.assertEqual(to_lines(changes), ["~ a: 1 -> 1.0", "- b.c = 2", "+ b.d = 3"])
        self.assertEqual(summary(changes), {"added": 1, "removed": 1, "changed": 1})

    def test_plain_outputs(self):
        config = Config.load([("base", {"name": "x", "port": 1, "password": "s"})])
        self.assertEqual(config.lines(), ['name = "x"', 'password = "***"', "port = 1"])
        self.assertEqual(config.lines(redacted=False)[1], 'password = "s"')
        self.assertEqual(config.report()[1], 'password = "***"  (base)')


if __name__ == "__main__":
    unittest.main()
