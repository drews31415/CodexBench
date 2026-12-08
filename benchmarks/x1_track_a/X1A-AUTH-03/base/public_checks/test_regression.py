import unittest

from auth_errors import AccountDisabled, InvalidCredentials, TokenRevoked
from hashing import PasswordHasher
from randomness import SequenceRandom
from service import AuthService


class ExistingBehaviour(unittest.TestCase):
    def test_current_policy_login_keeps_hash(self):
        svc = AuthService()
        svc.register("fay", "pw-fay")
        before = svc.users.get("fay").password_hash
        svc.login("fay", "pw-fay")
        self.assertEqual(svc.users.get("fay").password_hash, before)
        self.assertEqual(svc.audit.count("password_rehashed"), 0)
        self.assertFalse(svc.hasher.needs_rehash(before))

    def test_failed_logins_do_not_rehash(self):
        svc = AuthService()
        svc.register("gus", "pw-gus")
        before = svc.users.get("gus").password_hash
        svc.hasher.iterations = 5000
        with self.assertRaises(InvalidCredentials):
            svc.login("gus", "wrong")
        svc.disable_user("gus")
        with self.assertRaises(AccountDisabled):
            svc.login("gus", "pw-gus")
        self.assertEqual(svc.users.get("gus").password_hash, before)
        self.assertEqual(svc.users.get("gus").failed_attempts, 1)

    def test_change_password_still_revokes(self):
        svc = AuthService()
        svc.register("hal", "pw-hal")
        token = svc.login("hal", "pw-hal")
        svc.clock.advance(5)
        svc.sessions.change_password("hal", "pw-hal", "pw-hal-2")
        with self.assertRaises(TokenRevoked):
            svc.sessions.authenticate(token)
        self.assertEqual(svc.audit.names()[-1], "password_changed")

    def test_unknown_algorithm_and_format(self):
        hasher = PasswordHasher(SequenceRandom(b"t"))
        with self.assertRaises(ValueError):
            hasher.verify("pw", "md5$10$c2FsdA$ZGlnZXN0")
        with self.assertRaises(ValueError):
            hasher.verify("pw", "pbkdf2_sha256$x$c2FsdA$ZGlnZXN0")
        encoded = hasher.hash("pw")
        self.assertTrue(encoded.startswith("pbkdf2_sha256$1200$"))
        self.assertTrue(hasher.verify("pw", encoded))


if __name__ == "__main__":
    unittest.main()
