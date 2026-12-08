import unittest

from auth_errors import TokenRevoked
from service import AuthService


def make():
    svc = AuthService()
    svc.roles.define("reader", ["doc:read"])
    svc.roles.define("editor", ["doc:edit"], inherits=["reader"])
    svc.register("alice", "pw-alice-1", roles=["reader"])
    return svc


class RoleChangeRevokesTokens(unittest.TestCase):
    def test_grant_in_same_second_revokes_earlier_token(self):
        svc = make()
        before = svc.login("alice", "pw-alice-1")
        svc.grant_role("alice", "editor")
        with self.assertRaises(TokenRevoked):
            svc.sessions.authenticate(before)
        after = svc.login("alice", "pw-alice-1")
        self.assertEqual(svc.sessions.authenticate(after).username, "alice")
        self.assertTrue(svc.can(after, "doc:edit"))
        self.assertFalse(svc.can(before, "doc:read"))

    def test_revoke_and_replace_roles(self):
        svc = make()
        first = svc.login("alice", "pw-alice-1")
        svc.clock.advance(5)
        svc.revoke_role("alice", "reader")
        with self.assertRaises(TokenRevoked):
            svc.sessions.authenticate(first)
        second = svc.login("alice", "pw-alice-1")
        svc.replace_roles("alice", ["editor"])
        with self.assertRaises(TokenRevoked):
            svc.sessions.authenticate(second)

    def test_password_change_in_same_second(self):
        svc = make()
        before = svc.login("alice", "pw-alice-1")
        svc.sessions.change_password("alice", "pw-alice-1", "pw-alice-2")
        with self.assertRaises(TokenRevoked):
            svc.sessions.authenticate(before)
        after = svc.login("alice", "pw-alice-2")
        self.assertEqual(svc.sessions.authenticate(after).user_id, svc.users.get("alice").user_id)


if __name__ == "__main__":
    unittest.main()
