import unittest

from auth_errors import AccountLocked, InvalidCredentials, InvalidUsername
from identity import normalize_email, validate_username
from service import AuthService


class ExistingBehaviour(unittest.TestCase):
    def test_display_name_and_email(self):
        svc = AuthService()
        user = svc.register("  Alice.B ", "pw-1", email="Anna.Smith@STRA\u00dfE.Example ")
        self.assertEqual(user.username, "Alice.B")
        self.assertEqual(user.normalized, "alice.b")
        self.assertEqual(user.email, "Anna.Smith@stra\u00dfe.example")
        self.assertEqual(normalize_email(" Bob@MAIL.Example"), "Bob@mail.example")

    def test_invalid_usernames_still_rejected(self):
        for name in ("ab", "with space", "\u00e9lan", "x" * 33, "semi;colon"):
            with self.subTest(name=name):
                with self.assertRaises(InvalidUsername):
                    validate_username(name)

    def test_lockout_counts_case_variants_together(self):
        svc = AuthService(max_failures=3)
        svc.register("Bob", "pw-bob")
        for name in ("bob", "BOB", "Bob"):
            with self.assertRaises(InvalidCredentials):
                svc.login(name, "nope")
        with self.assertRaises(AccountLocked):
            svc.login("bob", "pw-bob")

    def test_audit_sequence_and_details(self):
        svc = AuthService()
        svc.register("carol", "pw-c")
        svc.clock.advance(7)
        svc.login("carol", "pw-c", scopes=["b", "a"])
        events = svc.audit.events()
        self.assertEqual([e.seq for e in events], [1, 2])
        self.assertEqual(events[1].at - events[0].at, 7)
        self.assertEqual(events[1].details, {"scopes": ["a", "b"]})
        self.assertEqual([e.event for e in svc.audit.since(1)], ["login"])
        self.assertEqual(svc.audit.count("login"), 1)
        self.assertEqual(svc.user_report("carol")["events"], 2)


if __name__ == "__main__":
    unittest.main()
