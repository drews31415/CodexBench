import unittest

from auth_errors import InvalidCredentials, TokenExpired, TokenInvalid, TokenRevoked
from service import AuthService


def make():
    svc = AuthService()
    svc.roles.define("reader", ["doc:read"])
    svc.roles.define("editor", ["doc:edit"], inherits=["reader"])
    svc.register("alice", "pw-alice-1", roles=["reader"])
    svc.register("bob", "pw-bob-1", roles=["editor"])
    return svc


class TokensStayValid(unittest.TestCase):
    def test_unchanged_role_set_keeps_tokens(self):
        svc = make()
        token = svc.login("alice", "pw-alice-1")
        svc.grant_role("alice", "reader")
        svc.revoke_role("alice", "editor")
        svc.replace_roles("alice", ["reader"])
        self.assertEqual(svc.sessions.authenticate(token).username, "alice")

    def test_other_users_and_login_activity_do_not_revoke(self):
        svc = make()
        alice = svc.login("alice", "pw-alice-1")
        svc.grant_role("bob", "reader")
        bob = svc.login("bob", "pw-bob-1")
        with self.assertRaises(InvalidCredentials):
            svc.login("alice", "wrong")
        again = svc.login("alice", "pw-alice-1")
        self.assertEqual(svc.sessions.authenticate(alice).username, "alice")
        self.assertEqual(svc.sessions.authenticate(again).username, "alice")
        self.assertEqual(svc.sessions.authenticate(bob).username, "bob")

    def test_logout_expiry_and_tampering(self):
        svc = make()
        one = svc.login("alice", "pw-alice-1")
        two = svc.login("alice", "pw-alice-1")
        svc.sessions.logout(one)
        with self.assertRaises(TokenRevoked):
            svc.sessions.authenticate(one)
        self.assertEqual(svc.sessions.authenticate(two).username, "alice")
        header, claims, signature = two.split(".")
        with self.assertRaises(TokenInvalid):
            svc.sessions.authenticate(header + "." + claims + "." + signature[::-1])
        svc.clock.advance(3600)
        with self.assertRaises(TokenExpired):
            svc.sessions.authenticate(two)

    def test_claims_keep_existing_values(self):
        svc = make()
        token = svc.login("alice", "pw-alice-1", scopes=["doc:read", "doc:*", "doc:read"])
        claims = svc.tokens.verify(token)
        self.assertEqual(claims["sub"], svc.users.get("alice").user_id)
        self.assertEqual(claims["scopes"], ["doc:*", "doc:read"])
        self.assertEqual(claims["exp"] - claims["iat"], 3600)
        self.assertEqual(claims["iat"], svc.clock.now())

    def test_later_password_change_still_revokes(self):
        svc = make()
        token = svc.login("alice", "pw-alice-1")
        svc.clock.advance(30)
        svc.sessions.change_password("alice", "pw-alice-1", "pw-alice-2")
        with self.assertRaises(TokenRevoked):
            svc.sessions.authenticate(token)
        with self.assertRaises(InvalidCredentials):
            svc.login("alice", "pw-alice-1")


if __name__ == "__main__":
    unittest.main()
