import hashlib
import unittest

from encoding import b64url_encode
from hashing import PasswordHasher, parse_hash
from randomness import SequenceRandom
from service import AuthService


def legacy(password, salt=b"legacy-salt-0001", iterations=400):
    digest = hashlib.pbkdf2_hmac("sha1", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha1$%d$%s$%s" % (iterations, b64url_encode(salt), b64url_encode(digest))


class HashUpgrade(unittest.TestCase):
    def test_verify_accepts_legacy_sha1(self):
        hasher = PasswordHasher(SequenceRandom(b"t"), iterations=1200)
        self.assertTrue(hasher.verify("open sesame", legacy("open sesame")))
        self.assertFalse(hasher.verify("open sesame!", legacy("open sesame")))

    def test_needs_rehash_only_for_weaker_hashes(self):
        hasher = PasswordHasher(SequenceRandom(b"t"), iterations=1200)
        stronger = PasswordHasher(SequenceRandom(b"u"), iterations=2000).hash("pw")
        weaker = PasswordHasher(SequenceRandom(b"v"), iterations=800).hash("pw")
        self.assertFalse(hasher.needs_rehash(stronger))
        self.assertTrue(hasher.needs_rehash(weaker))
        self.assertTrue(hasher.needs_rehash(legacy("pw")))

    def test_login_upgrades_without_revoking_tokens(self):
        svc = AuthService()
        svc.register("dave", "pw-dave")
        first = svc.login("dave", "pw-dave")
        svc.hasher.iterations = 2400
        svc.clock.advance(10)
        second = svc.login("dave", "pw-dave")
        stored = svc.users.get("dave").password_hash
        self.assertEqual(parse_hash(stored)[:2], ("pbkdf2_sha256", 2400))
        self.assertEqual(svc.audit.names()[-2:], ["password_rehashed", "login"])
        self.assertEqual(svc.sessions.authenticate(first).username, "dave")
        self.assertEqual(svc.sessions.authenticate(second).username, "dave")
        svc.login("dave", "pw-dave")
        self.assertEqual(svc.audit.count("password_rehashed"), 1)

    def test_legacy_account_is_upgraded_on_login(self):
        svc = AuthService()
        svc.users.create_user("erin", legacy("pw-erin"))
        svc.login("erin", "pw-erin")
        stored = svc.users.get("erin").password_hash
        self.assertEqual(parse_hash(stored)[:2], ("pbkdf2_sha256", svc.hasher.iterations))
        self.assertTrue(svc.hasher.verify("pw-erin", stored))


if __name__ == "__main__":
    unittest.main()
