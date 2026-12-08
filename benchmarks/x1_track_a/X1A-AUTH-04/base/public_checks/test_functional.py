import unittest

from auth_errors import RoleCycleError
from service import AuthService


class DenyRules(unittest.TestCase):
    def test_child_deny_overrides_inherited_wildcard(self):
        svc = AuthService()
        svc.roles.define("staff", ["doc:*"])
        svc.roles.define("auditor", ["!doc:delete"], inherits=["staff"])
        user = svc.register("ivy", "pw-ivy", roles=["auditor"])
        self.assertTrue(svc.policy.is_allowed(user, "doc:read"))
        self.assertFalse(svc.policy.is_allowed(user, "doc:delete"))
        token = svc.login("ivy", "pw-ivy")
        self.assertFalse(svc.can(token, "doc:delete"))
        self.assertTrue(svc.can(token, "doc:edit"))

    def test_wildcard_deny_from_another_role(self):
        svc = AuthService()
        svc.roles.define("editor", ["doc:*", "report:read"])
        svc.roles.define("suspended", ["!doc:*"])
        user = svc.register("jon", "pw-jon", roles=["editor", "suspended"])
        self.assertFalse(svc.policy.is_allowed(user, "doc:read"))
        self.assertFalse(svc.policy.is_allowed(user, "doc:page:read"))
        self.assertTrue(svc.policy.is_allowed(user, "report:read"))

    def test_deny_beats_ownership(self):
        svc = AuthService()
        svc.roles.define("writer", ["doc:edit:own", "!doc:edit"])
        user = svc.register("kim", "pw-kim", roles=["writer"])
        self.assertFalse(svc.policy.is_allowed(user, "doc:edit", {"owner_id": user.user_id}))

    def test_extend_rejects_cycles(self):
        svc = AuthService()
        svc.roles.define("a", ["x:1"])
        svc.roles.define("b", ["x:2"], inherits=["a"])
        with self.assertRaises(RoleCycleError):
            svc.roles.extend("a", ["b"])
        self.assertEqual(svc.roles.get("a").inherits, ())
        with self.assertRaises(RoleCycleError):
            svc.roles.extend("b", ["b"])
        self.assertEqual(svc.roles.get("b").inherits, ("a",))
        self.assertEqual(svc.roles.expand("b"), frozenset({"x:1", "x:2"}))


if __name__ == "__main__":
    unittest.main()
