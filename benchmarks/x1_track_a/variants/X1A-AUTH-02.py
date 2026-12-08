"""X1A-AUTH-02 variants, written from the public task package (task.json, base, public checks)."""

_NORMALIZE = '''    if not isinstance(name, str):
        raise InvalidUsername("username must be a string")
    return fold(name)
'''
_AUDIT_RECORD = '''        self._events.append(AuditEvent(seq, self._clock.now(), event, username, dict(sorted(details.items()))))'''
_AUDIT_FOR_USER = '''        return [e for e in self._events if e.username == username]'''

VARIANTS = [
    {
        "name": "alt-normalize-chain",
        "kind": "alternative",
        "intent": "NFKC, casefold, strip inside normalize_username only; audit normalizes on write and on query.",
        "edits": [
            ("identity.py", "import re\n", "import re\nimport unicodedata\n"),
            ("identity.py", _NORMALIZE, '''    if not isinstance(name, str):
        raise InvalidUsername("username must be a string")
    return unicodedata.normalize("NFKC", name).casefold().strip()
'''),
            ("audit.py", "from dataclasses import dataclass, field\n",
             "from dataclasses import dataclass, field\n\nfrom identity import normalize_username\n"),
            ("audit.py", _AUDIT_RECORD, '''        self._events.append(AuditEvent(seq, self._clock.now(), event, normalize_username(username),
                                       dict(sorted(details.items()))))'''),
            ("audit.py", _AUDIT_FOR_USER, '''        key = normalize_username(username)
        return [e for e in self._events if e.username == key]'''),
        ],
    },
    {
        "name": "alt-audit-index",
        "kind": "alternative",
        "intent": "A separate username key helper in identity; the audit log keeps a per-user index of sequence numbers.",
        "edits": [
            ("identity.py", "_ALLOWED = re.compile(r\"[a-z0-9._-]+\")\n", '''_ALLOWED = re.compile(r"[a-z0-9._-]+")


def _username_key(text: str) -> str:
    from unicodedata import normalize
    folded = normalize("NFKC", text).casefold()
    return folded.strip()
'''),
            ("identity.py", "    return fold(name)\n", "    return _username_key(name)\n"),
            ("audit.py", '''        self._events: list[AuditEvent] = []
''', '''        self._events: list[AuditEvent] = []
        self._by_user: dict[str, list[int]] = {}

    @staticmethod
    def _key(username):
        from identity import normalize_username
        return normalize_username(username) if isinstance(username, str) else username
'''),
            ("audit.py", _AUDIT_RECORD, '''        key = self._key(username)
        self._events.append(AuditEvent(seq, self._clock.now(), event, key, dict(sorted(details.items()))))
        self._by_user.setdefault(key, []).append(seq)'''),
            ("audit.py", _AUDIT_FOR_USER, '''        return [self._events[seq - 1] for seq in self._by_user.get(self._key(username), [])]'''),
        ],
    },
    {
        "name": "partial-shared-fold",
        "kind": "partial",
        "intent": "Changes the shared fold() helper. Violates: e-mail domains must keep str.lower() (no casefold/NFKC).",
        "edits": [
            ("identity.py", "import re\n", "import re\nimport unicodedata\n"),
            ("identity.py", "    return text.strip().lower()\n", '''    return unicodedata.normalize("NFKC", text).casefold().strip()
'''),
            ("audit.py", _AUDIT_FOR_USER, '''        from identity import normalize_username
        return [e for e in self._events if normalize_username(e.username) == normalize_username(username)]'''),
            ("audit.py", _AUDIT_RECORD, '''        from identity import normalize_username
        self._events.append(AuditEvent(seq, self._clock.now(), event, normalize_username(username),
                                       dict(sorted(details.items()))))'''),
        ],
    },
    {
        "name": "partial-identity-only",
        "kind": "partial",
        "intent": "Unicode folding in identity, audit log untouched. Violates: audit records and queries normalized usernames.",
        "edits": [
            ("identity.py", "import re\n", "import re\nimport unicodedata\n"),
            ("identity.py", _NORMALIZE, '''    if not isinstance(name, str):
        raise InvalidUsername("username must be a string")
    return unicodedata.normalize("NFKC", name).casefold().strip()
'''),
            ("users.py", "        self._next_id = 1\n", "        self._next_id = 1  # keys are NFKC+casefold\n"),
        ],
    },
    {
        "name": "partial-length-on-input",
        "kind": "partial",
        "intent": "Folds correctly but checks the length limits on the typed text. Violates: length limits apply to the normalized form.",
        "edits": [
            ("identity.py", "import re\n", "import re\nimport unicodedata\n"),
            ("identity.py", _NORMALIZE, '''    if not isinstance(name, str):
        raise InvalidUsername("username must be a string")
    return unicodedata.normalize("NFKC", name).casefold().strip()
'''),
            ("identity.py", "    if not MIN_LENGTH <= len(normalized) <= MAX_LENGTH:",
             "    if not MIN_LENGTH <= len(name.strip()) <= MAX_LENGTH:"),
            ("audit.py", "from dataclasses import dataclass, field\n",
             "from dataclasses import dataclass, field\n\nfrom identity import normalize_username\n"),
            ("audit.py", _AUDIT_RECORD, '''        self._events.append(AuditEvent(seq, self._clock.now(), event, normalize_username(username),
                                       dict(sorted(details.items()))))'''),
            ("audit.py", _AUDIT_FOR_USER, '''        return [e for e in self._events if e.username == normalize_username(username)]'''),
        ],
    },
]
