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
