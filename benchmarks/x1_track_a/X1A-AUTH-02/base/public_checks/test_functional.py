import unittest

from auth_errors import DuplicateUser, InvalidCredentials
from identity import normalize_username, validate_username
from service import AuthService


class UnicodeNormalization(unittest.TestCase):
    def test_normalize_username_folds_unicode(self):
        self.assertEqual(normalize_username("\uff21\uff2c\uff29\uff23\uff25"), "alice")
        self.assertEqual(normalize_username(" \ufb01ona "), "fiona")
        self.assertEqual(normalize_username("Stra\u00dfe"), "strasse")
        self.assertEqual(validate_username("\uff22\uff4f\uff42_01"), "bob_01")

    def test_store_and_login_use_the_folded_name(self):
        svc = AuthService()
        user = svc.register("Stra\u00dfe", "pw-1")
        with self.assertRaises(DuplicateUser):
            svc.register("STRASSE", "pw-2")
        self.assertIs(svc.users.get("strasse"), user)
        self.assertEqual(user.username, "Stra\u00dfe")
        token = svc.login("\uff33\uff34\uff32\uff21\uff33\uff33\uff25", "pw-1")
        self.assertEqual(svc.sessions.authenticate(token).user_id, user.user_id)
        with self.assertRaises(InvalidCredentials):
            svc.login("strasse", "pw-2")

    def test_audit_log_uses_normalized_usernames(self):
        svc = AuthService()
        svc.register("Alice", "pw-1")
        with self.assertRaises(InvalidCredentials):
            svc.login("ALICE", "wrong")
        svc.login("\uff41\uff4c\uff49\uff43\uff45", "pw-1")
        events = svc.audit.for_user("ALICE")
        self.assertEqual([e.event for e in events], ["user_created", "login_failed", "login"])
        self.assertEqual({e.username for e in events}, {"alice"})


if __name__ == "__main__":
    unittest.main()
