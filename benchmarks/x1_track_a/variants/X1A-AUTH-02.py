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


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-fold-pipeline',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): a separate fold_unicode step pipeline (NFKC, casefold, strip) behind normalize_username while the shared fold stays for e-mail domains; AuditLog files and queries events through an injectable subject_key that falls back to the raw value for non-names.',
        "edits": [
            ('audit.py',
             'from dataclasses import dataclass, field\n\n',
             'from dataclasses import dataclass, field\n\nfrom auth_errors import InvalidUsername\nfrom identity import normalize_username\n\n\ndef _subject_key(username):\n    """The normalized username an event is filed under; non-names are kept as given."""\n    try:\n        return normalize_username(username)\n    except InvalidUsername:\n        return username\n\n'),
            ('audit.py',
             'class AuditLog:\n    def __init__(self, clock):\n',
             'class AuditLog:\n    subject_key = staticmethod(_subject_key)\n\n    def __init__(self, clock):\n'),
            ('audit.py',
             '        self._events.append(AuditEvent(seq, self._clock.now(), event, username, dict(sorted(details.items()))))\n',
             '        subject = self.subject_key(username)\n        self._events.append(AuditEvent(seq, self._clock.now(), event, subject, dict(sorted(details.items()))))\n'),
            ('audit.py',
             '        """Events about ``username``, in order."""\n        return [e for e in self._events if e.username == username]\n',
             '        """Events about ``username`` (compared in normalized form), in order."""\n        subject = self.subject_key(username)\n        return [e for e in self._events if e.username == subject]\n'),
            ('identity.py',
             'import re\n\n',
             'import re\nimport unicodedata\n\n'),
            ('identity.py',
             '\ndef normalize_username(name: str) -> str:\n',
             '\n# Username folding, applied in this order. E-mail domains keep using ``fold`` above.\n_USERNAME_STEPS = (\n    lambda text: unicodedata.normalize("NFKC", text),\n    str.casefold,\n    str.strip,\n)\n\n\ndef fold_unicode(text: str) -> str:\n    """NFKC, then full case folding, then surrounding whitespace removed."""\n    for step in _USERNAME_STEPS:\n        text = step(text)\n    return text\n\n\ndef normalize_username(name: str) -> str:\n'),
            ('identity.py',
             '    return fold(name)\n',
             '    return fold_unicode(name)\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
