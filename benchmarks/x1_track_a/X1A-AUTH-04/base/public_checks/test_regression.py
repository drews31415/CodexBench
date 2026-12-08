import unittest

from auth_errors import UnknownRole
from policy import matches
from service import AuthService


class ExistingBehaviour(unittest.TestCase):
    def test_diamond_inheritance_is_allowed(self):
        svc = AuthService()
        svc.roles.define("base", ["doc:read"])
        svc.roles.define("left", ["doc:edit"], inherits=["base"])
        svc.roles.define("right", ["report:read"], inherits=["base"])
        svc.roles.define("top", ["admin:panel"], inherits=["left"])
        svc.roles.extend("top", ["right"])
        self.assertEqual(svc.roles.ancestors("top"), ["base", "left", "right"])
        self.assertEqual(svc.roles.expand("top"),
                         frozenset({"doc:read", "doc:edit", "report:read", "admin:panel"}))

    def test_expand_keeps_deny_strings(self):
        svc = AuthService()
        svc.roles.define("base", ["doc:*"])
        svc.roles.define("limited", ["!doc:delete"], inherits=["base"])
        self.assertEqual(svc.roles.permissions_for(["limited"]), frozenset({"doc:*", "!doc:delete"}))

    def test_matching_rules_and_ownership(self):
        self.assertTrue(matches("doc:*", "doc:read"))
        self.assertTrue(matches("doc:*", "doc:page:read"))
        self.assertFalse(matches("doc:*", "doc"))
        self.assertFalse(matches("doc:*", "docs:read"))
        self.assertTrue(matches("*", "anything"))
        svc = AuthService()
        svc.roles.define("author", ["doc:edit:own", "doc:read"])
        user = svc.register("lee", "pw-lee", roles=["author"])
        self.assertTrue(svc.policy.is_allowed(user, "doc:edit", {"owner_id": user.user_id}))
        self.assertFalse(svc.policy.is_allowed(user, "doc:edit", {"owner_id": "u9999"}))
        self.assertFalse(svc.policy.is_allowed(user, "doc:edit"))

    def test_scopes_unknown_roles_and_disabled_users(self):
        svc = AuthService()
        svc.roles.define("editor", ["doc:*"])
        svc.register("max", "pw-max", roles=["editor"])
        token = svc.login("max", "pw-max", scopes=["doc:read"])
        self.assertTrue(svc.can(token, "doc:read"))
        self.assertFalse(svc.can(token, "doc:edit"))
        key = svc.create_api_key("max", "ci", scopes=["doc:*"])
        self.assertTrue(svc.api_key_allows(key, "doc:edit"))
        with self.assertRaises(UnknownRole):
            svc.roles.define("child", [], inherits=["missing"])
        with self.assertRaises(UnknownRole):
            svc.roles.extend("editor", ["missing"])
        svc.disable_user("max")
        self.assertFalse(svc.policy.is_allowed(svc.users.get("max"), "doc:read"))


if __name__ == "__main__":
    unittest.main()
