"""X1A-AUTH-01 variants, written from the public task package (task.json, base, public checks)."""

_SET_ROLES = '''    def set_roles(self, user_id: str, roles) -> None:
        user = self.get_by_id(user_id)
        user.roles = set(roles)

    def add_role(self, user_id: str, role: str) -> None:
        user = self.get_by_id(user_id)
        user.roles.add(role)

    def remove_role(self, user_id: str, role: str) -> None:
        user = self.get_by_id(user_id)
        user.roles.discard(role)
'''
_SET_HASH = '''        user.password_hash = encoded
        user.tokens_valid_after = self._clock.now()
'''
_TIME_CHECK = '''        if user.tokens_valid_after is not None and claims["iat"] < user.tokens_valid_after:
            raise TokenRevoked(claims["jti"])
'''

VARIANTS = [
    {
        "name": "alt-epoch-claim",
        "kind": "alternative",
        "intent": "Per-user epoch counter bumped on real role-set changes and password changes; tokens carry it.",
        "edits": [
            ("users.py", "    disabled: bool = False\n", "    disabled: bool = False\n    token_epoch: int = 0\n"),
            ("users.py", _SET_ROLES, '''    def _replace_roles(self, user, roles) -> None:
        if set(roles) != user.roles:
            user.roles = set(roles)
            user.token_epoch += 1

    def set_roles(self, user_id: str, roles) -> None:
        self._replace_roles(self.get_by_id(user_id), roles)

    def add_role(self, user_id: str, role: str) -> None:
        user = self.get_by_id(user_id)
        self._replace_roles(user, user.roles | {role})

    def remove_role(self, user_id: str, role: str) -> None:
        user = self.get_by_id(user_id)
        self._replace_roles(user, user.roles - {role})
'''),
            ("users.py", _SET_HASH, _SET_HASH + "        user.token_epoch += 1\n"),
            ("tokens.py", '''            "scopes": sorted(set(scopes)),
        }''', '''            "scopes": sorted(set(scopes)),
            "epoch": getattr(user, "token_epoch", 0),
        }'''),
            ("sessions.py", _TIME_CHECK, _TIME_CHECK + '''        if claims.get("epoch", 0) != user.token_epoch:
            raise TokenRevoked(claims["jti"])
'''),
        ],
    },
    {
        "name": "alt-server-side-revision",
        "kind": "alternative",
        "intent": "Stateful: the token service remembers each jti's user revision; no new claim.",
        "edits": [
            ("users.py", "    disabled: bool = False\n", "    disabled: bool = False\n    revision: int = 0\n"),
            ("users.py", _SET_ROLES, '''    def set_roles(self, user_id: str, roles) -> None:
        user = self.get_by_id(user_id)
        new = set(roles)
        if new != user.roles:
            user.roles = new
            user.revision += 1

    def add_role(self, user_id: str, role: str) -> None:
        user = self.get_by_id(user_id)
        if role not in user.roles:
            user.roles.add(role)
            user.revision += 1

    def remove_role(self, user_id: str, role: str) -> None:
        user = self.get_by_id(user_id)
        if role in user.roles:
            user.roles.discard(role)
            user.revision += 1
'''),
            ("users.py", _SET_HASH, _SET_HASH + "        user.revision += 1\n"),
            ("tokens.py", "        self.ttl_seconds = ttl_seconds\n",
             "        self.ttl_seconds = ttl_seconds\n        self._revision_at_issue: dict[str, int] = {}\n"),
            ("tokens.py", '''        signing_input = b64url_encode(canonical_json(HEADER)) + "." + b64url_encode(canonical_json(claims))
        return signing_input''', '''        signing_input = b64url_encode(canonical_json(HEADER)) + "." + b64url_encode(canonical_json(claims))
        self._revision_at_issue[claims["jti"]] = getattr(user, "revision", 0)
        return signing_input'''),
            ("tokens.py", '''    def decode_unverified''', '''    def revision_at_issue(self, jti: str):
        """The user's revision when ``jti`` was issued here, or None for unknown tokens."""
        return self._revision_at_issue.get(jti)

    def decode_unverified'''),
            ("sessions.py", _TIME_CHECK, _TIME_CHECK + '''        issued = self.tokens.revision_at_issue(claims["jti"])
        if issued is not None and issued != user.revision:
            raise TokenRevoked(claims["jti"])
'''),
        ],
    },
    {
        "name": "partial-time-cutoff-for-roles",
        "kind": "partial",
        "intent": "Role changes reuse the per-second cut-off. Violates: same-second tokens issued before a change must be rejected.",
        "edits": [
            ("users.py", _SET_ROLES, '''    def set_roles(self, user_id: str, roles) -> None:
        user = self.get_by_id(user_id)
        if set(roles) != user.roles:
            user.roles = set(roles)
            user.tokens_valid_after = self._clock.now()

    def add_role(self, user_id: str, role: str) -> None:
        self.set_roles(user_id, self.get_by_id(user_id).roles | {role})

    def remove_role(self, user_id: str, role: str) -> None:
        self.set_roles(user_id, self.get_by_id(user_id).roles - {role})
'''),
            ("sessions.py", '''        if user.tokens_valid_after is not None and claims["iat"] < user.tokens_valid_after:''',
             '''        if user.tokens_valid_after is not None and claims["iat"] < user.tokens_valid_after:  # role cut-off too'''),
        ],
    },
    {
        "name": "partial-role-fingerprint",
        "kind": "partial",
        "intent": "Token carries a hash of roles and password hash. Violates: after a change that is later undone (A->B->A) the earlier token becomes valid again.",
        "edits": [
            ("tokens.py", '''            "scopes": sorted(set(scopes)),
        }''', '''            "scopes": sorted(set(scopes)),
            "authz": authz_fingerprint(user),
        }'''),
            ("tokens.py", '''class TokenService:''', '''def authz_fingerprint(user) -> str:
    state = [sorted(getattr(user, "roles", ())), getattr(user, "password_hash", "")]
    return b64url_encode(hmac_sha256(b"authz-fingerprint-key", canonical_json(state)))[:22]


class TokenService:'''),
            ("sessions.py", "from policy import matches\n", "from policy import matches\nfrom tokens import authz_fingerprint\n"),
            ("sessions.py", _TIME_CHECK, _TIME_CHECK + '''        if "authz" in claims and claims["authz"] != authz_fingerprint(user):
            raise TokenRevoked(claims["jti"])
'''),
        ],
    },
    {
        "name": "partial-bump-on-every-call",
        "kind": "partial",
        "intent": "Epoch bumped on every role call. Violates: calls that leave the role set unchanged must not invalidate tokens.",
        "edits": [
            ("users.py", "    disabled: bool = False\n", "    disabled: bool = False\n    token_epoch: int = 0\n"),
            ("users.py", "        user.roles = set(roles)\n", "        user.roles = set(roles)\n        user.token_epoch += 1\n"),
            ("users.py", "        user.roles.add(role)\n", "        user.roles.add(role)\n        user.token_epoch += 1\n"),
            ("users.py", "        user.roles.discard(role)\n", "        user.roles.discard(role)\n        user.token_epoch += 1\n"),
            ("users.py", _SET_HASH, _SET_HASH + "        user.token_epoch += 1\n"),
            ("tokens.py", '''            "scopes": sorted(set(scopes)),
        }''', '''            "scopes": sorted(set(scopes)),
            "epoch": user.token_epoch,
        }'''),
            ("sessions.py", _TIME_CHECK, _TIME_CHECK + '''        if claims.get("epoch") != user.token_epoch:
            raise TokenRevoked(claims["jti"])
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
        "name": 'alt-independent-issued-ledger',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): UserStore notifies credential listeners only when the role set or password really changes; TokenService keeps a server-side ledger of issued jti per subject and SessionManager revokes every jti issued so far, so same-second ordering needs no new claim.',
        "edits": [
            ('sessions.py',
             '        self._revoked: set[str] = set()\n\n',
             '        self._revoked: set[str] = set()\n        register = getattr(users, "add_credentials_listener", None)\n        if register is not None:\n            register(self._revoke_issued_tokens)\n\n    def _revoke_issued_tokens(self, user_id: str) -> None:\n        """Roles or password changed: every token issued to the user so far is revoked."""\n        issued = getattr(self.tokens, "issued_for", None)\n        if issued is not None:\n            self._revoked.update(issued(user_id))\n\n'),
            ('tokens.py',
             '        self.ttl_seconds = ttl_seconds\n\n',
             '        self.ttl_seconds = ttl_seconds\n        self._issued: dict[str, list[str]] = {}\n\n'),
            ('tokens.py',
             '        signing_input = b64url_encode(canonical_json(HEADER)) + "." + b64url_encode(canonical_json(claims))\n        return signing_input + "." + self._sign(signing_input)\n',
             '        signing_input = b64url_encode(canonical_json(HEADER)) + "." + b64url_encode(canonical_json(claims))\n        self._issued.setdefault(claims["sub"], []).append(claims["jti"])\n        return signing_input + "." + self._sign(signing_input)\n'),
            ('tokens.py',
             '        return signing_input + "." + self._sign(signing_input)\n\n',
             '        return signing_input + "." + self._sign(signing_input)\n\n    def issued_for(self, subject: str) -> list[str]:\n        """Token ids issued so far for ``subject``, oldest first."""\n        return list(self._issued.get(subject, ()))\n\n'),
            ('users.py',
             '        self._next_id = 1\n\n',
             '        self._next_id = 1\n        self._credential_listeners = []\n\n    def add_credentials_listener(self, callback) -> None:\n        """Call ``callback(user_id)`` whenever a user\'s roles or password really change."""\n        self._credential_listeners.append(callback)\n\n    def _credentials_changed(self, user: User) -> None:\n        user.tokens_valid_after = self._clock.now()\n        for callback in list(self._credential_listeners):\n            callback(user.user_id)\n\n'),
            ('users.py',
             '        user.roles = set(roles)\n',
             '        replacement = set(roles)\n        changed = replacement != user.roles\n        user.roles = replacement\n        if changed:\n            self._credentials_changed(user)\n'),
            ('users.py',
             '        user.roles.add(role)\n',
             '        if role not in user.roles:\n            user.roles.add(role)\n            self._credentials_changed(user)\n'),
            ('users.py',
             '        user.roles.discard(role)\n',
             '        if role in user.roles:\n            user.roles.discard(role)\n            self._credentials_changed(user)\n'),
            ('users.py',
             '        user.password_hash = encoded\n        user.tokens_valid_after = self._clock.now()\n\n',
             '        user.password_hash = encoded\n        self._credentials_changed(user)\n\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
