"""X1A-AUTH-03 variants, written from the public task package (task.json, base, public checks)."""

_DIGESTS = '_DIGESTS = {"pbkdf2_sha256": "sha256"}\n'
_NEEDS = "        return algorithm != ALGORITHM or iterations != self.iterations\n"
_LOGIN_OK = '''        self.users.reset_failures(user.user_id)
        token = self.tokens.issue(user, scopes)
'''

VARIANTS = [
    {
        "name": "alt-store-method",
        "kind": "alternative",
        "intent": "Digest table gains sha1; a new UserStore method stores a hash without touching the token cut-off.",
        "edits": [
            ("hashing.py", _DIGESTS, '_DIGESTS = {"pbkdf2_sha256": "sha256", "pbkdf2_sha1": "sha1"}\n'),
            ("hashing.py", _NEEDS, "        return algorithm != ALGORITHM or iterations < self.iterations\n"),
            ("users.py", "    def record_failure(", '''    def upgrade_password_hash(self, user_id: str, encoded: str) -> None:
        """Replace the stored hash with an equivalent stronger one; tokens stay valid."""
        self.get_by_id(user_id).password_hash = encoded

    def record_failure('''),
            ("sessions.py", _LOGIN_OK, '''        self.users.reset_failures(user.user_id)
        if self.hasher.needs_rehash(user.password_hash):
            self.users.upgrade_password_hash(user.user_id, self.hasher.hash(password))
            self.audit.record("password_rehashed", user.username)
        token = self.tokens.issue(user, scopes)
'''),
        ],
    },
    {
        "name": "alt-algorithm-registry",
        "kind": "alternative",
        "intent": "Algorithms as a registry of derive functions; the session assigns the upgraded hash directly.",
        "edits": [
            ("hashing.py", '''def _derive(algorithm: str, password: str, salt: bytes, iterations: int) -> bytes:
    try:
        name = _DIGESTS[algorithm]
    except KeyError:
        raise ValueError(f"unsupported hash algorithm: {algorithm}") from None
    return hashlib.pbkdf2_hmac(name, password.encode("utf-8"), salt, iterations)
''', '''LEGACY_ALGORITHMS = {"pbkdf2_sha1": lambda p, s, n: hashlib.pbkdf2_hmac("sha1", p, s, n)}


def _derive(algorithm: str, password: str, salt: bytes, iterations: int) -> bytes:
    if algorithm in _DIGESTS:
        return hashlib.pbkdf2_hmac(_DIGESTS[algorithm], password.encode("utf-8"), salt, iterations)
    if algorithm in LEGACY_ALGORITHMS:
        return LEGACY_ALGORITHMS[algorithm](password.encode("utf-8"), salt, iterations)
    raise ValueError(f"unsupported hash algorithm: {algorithm}")
'''),
            ("hashing.py", _NEEDS, '''        if algorithm != ALGORITHM:
            return True
        return iterations < self.iterations
'''),
            ("sessions.py", _LOGIN_OK, '''        self.users.reset_failures(user.user_id)
        self._upgrade_hash(user, password)
        token = self.tokens.issue(user, scopes)
'''),
            ("sessions.py", "    def _claims(self, token: str) -> dict:", '''    def _upgrade_hash(self, user, password: str) -> None:
        if not self.hasher.needs_rehash(user.password_hash):
            return
        user.password_hash = self.hasher.hash(password)  # same password: earlier tokens stay valid
        self.audit.record("password_rehashed", user.username)

    def _claims(self, token: str) -> dict:'''),
        ],
    },
    {
        "name": "partial-rehash-revokes",
        "kind": "partial",
        "intent": "Stores the upgrade through set_password_hash. Violates: the rehash must not invalidate issued tokens.",
        "edits": [
            ("hashing.py", _DIGESTS, '_DIGESTS = {"pbkdf2_sha256": "sha256", "pbkdf2_sha1": "sha1"}\n'),
            ("hashing.py", _NEEDS, "        return algorithm != ALGORITHM or iterations < self.iterations\n"),
            ("sessions.py", _LOGIN_OK, '''        self.users.reset_failures(user.user_id)
        if self.hasher.needs_rehash(user.password_hash):
            self.users.set_password_hash(user.user_id, self.hasher.hash(password))
            self.audit.record("password_rehashed", user.username)
        token = self.tokens.issue(user, scopes)
'''),
        ],
    },
    {
        "name": "partial-keeps-not-equal",
        "kind": "partial",
        "intent": "Leaves needs_rehash comparing with !=. Violates: hashes stronger than the policy are kept.",
        "edits": [
            ("hashing.py", _DIGESTS, '_DIGESTS = {"pbkdf2_sha256": "sha256", "pbkdf2_sha1": "sha1"}\n'),
            ("users.py", "    def record_failure(", '''    def store_rehash(self, user_id: str, encoded: str) -> None:
        self.get_by_id(user_id).password_hash = encoded

    def record_failure('''),
            ("sessions.py", _LOGIN_OK, '''        self.users.reset_failures(user.user_id)
        if self.hasher.needs_rehash(user.password_hash):
            self.users.store_rehash(user.user_id, self.hasher.hash(password))
            self.audit.record("password_rehashed", user.username)
        token = self.tokens.issue(user, scopes)
'''),
        ],
    },
    {
        "name": "partial-iterations-only",
        "kind": "partial",
        "intent": "Verifies sha1 but rehashes on iteration count alone. Violates: any algorithm other than pbkdf2_sha256 needs a rehash.",
        "edits": [
            ("hashing.py", _DIGESTS, '_DIGESTS = {"pbkdf2_sha256": "sha256", "pbkdf2_sha1": "sha1"}\n'),
            ("hashing.py", _NEEDS, "        return iterations < self.iterations\n"),
            ("users.py", "    def record_failure(", '''    def store_rehash(self, user_id: str, encoded: str) -> None:
        self.get_by_id(user_id).password_hash = encoded

    def record_failure('''),
            ("sessions.py", _LOGIN_OK, '''        self.users.reset_failures(user.user_id)
        if self.hasher.needs_rehash(user.password_hash):
            self.users.store_rehash(user.user_id, self.hasher.hash(password))
            self.audit.record("password_rehashed", user.username)
        token = self.tokens.issue(user, scopes)
'''),
        ],
    },
]


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-hash-swap',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): sha1 added to the verifiable scheme table, needs_rehash only for another algorithm or fewer iterations; login upgrades through a compare-and-swap UserStore.upgrade_password_hash that never touches the token cut-off, recording password_rehashed before login.',
        "edits": [
            ('hashing.py',
             '_DIGESTS = {"pbkdf2_sha256": "sha256"}\n',
             '# Verifiable schemes -> hashlib digest name. Only ALGORITHM is used for new hashes;\n# the others are accepted at login and upgraded there.\n_DIGESTS = {"pbkdf2_sha256": "sha256", "pbkdf2_sha1": "sha1"}\nLEGACY_ALGORITHMS = frozenset(_DIGESTS) - {ALGORITHM}\n'),
            ('hashing.py',
             '        return algorithm != ALGORITHM or iterations != self.iterations\n',
             '        if algorithm != ALGORITHM:\n            return True\n        # A stronger stored hash (more iterations than the policy) is left alone.\n        return iterations < self.iterations\n'),
            ('sessions.py',
             '        self.users.reset_failures(user.user_id)\n        token = self.tokens.issue(user, scopes)\n',
             '        self.users.reset_failures(user.user_id)\n        self._upgrade_stored_hash(user, password)\n        token = self.tokens.issue(user, scopes)\n'),
            ('sessions.py',
             '        return token\n\n',
             '        return token\n\n    def _upgrade_stored_hash(self, user, password: str) -> None:\n        """After a successful check, re-hash a hash weaker than the current policy."""\n        stored = user.password_hash\n        if not self.hasher.needs_rehash(stored):\n            return\n        if self.users.upgrade_password_hash(user.user_id, stored, self.hasher.hash(password)):\n            self.audit.record("password_rehashed", user.username)\n\n'),
            ('users.py',
             '\n    def record_failure(self, user_id: str, max_failures: int, lockout_seconds: int) -> bool:\n',
             '\n    def upgrade_password_hash(self, user_id: str, expected: str, encoded: str) -> bool:\n        """Swap ``expected`` for ``encoded`` (same password, stronger hash). Tokens stay valid.\n\n        Return False and change nothing when the stored hash is no longer ``expected``.\n        """\n        user = self.get_by_id(user_id)\n        if user.password_hash != expected:\n            return False\n        user.password_hash = encoded\n        return True\n\n    def record_failure(self, user_id: str, max_failures: int, lockout_seconds: int) -> bool:\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
