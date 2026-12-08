import unittest

from config import Config
from diff import to_lines

TEXT = """[app]
name = "shop"
[db]
user = "app"
password = "pw"
dsn = "postgres://${db.user}:${db.password}@h"
url = "${db.dsn}?x=1"
[api]
token = "t0k"
[log]
header = "Bearer ${api.token}"
"""

NEW = """[app]
name = "shop2"
[db]
user = "app"
password = "pw2"
dsn = "postgres://${db.user}:${db.password}@h"
[log]
header = "Bearer ${db.password}"
"""


class DerivedSecrets(unittest.TestCase):
    def test_secret_paths(self):
        config = Config.load([("base", TEXT)])
        self.assertEqual(sorted(config.secrets()), ["api.token", "db.dsn", "db.password", "db.url", "log.header"])

    def test_outputs_hide_secrets(self):
        config = Config.load([("base", TEXT)])
        outputs = [config.dump(), "\n".join(config.lines()), "\n".join(config.report()), repr(config.as_dict(True))]
        for text in outputs:
            for secret in ("pw", "t0k"):
                self.assertNotIn(secret, text.replace("postgres", ""))
        self.assertEqual(config.as_dict(True)["db"]["url"], "***")
        self.assertIn('app.name = "shop"', config.lines())

    def test_diff_hides_secrets(self):
        old = Config.load([("base", TEXT)])
        new = Config.load([("base", NEW)])
        lines = to_lines(old.diff(new))
        self.assertEqual(lines, [
            "- api.token = '***'",
            "~ app.name: 'shop' -> 'shop2'",
            "~ db.dsn: '***' -> '***'",
            "~ db.password: '***' -> '***'",
            "- db.url = '***'",
            "~ log.header: '***' -> '***'",
        ])


if __name__ == "__main__":
    unittest.main()
