"""X1A-CONF-04 variants, written from the public task package (task.json, base, public checks)."""

_WORDS = '''TRUE_WORDS = ("true",)
FALSE_WORDS = ("false",)
'''
_WORDS_FIXED = '''TRUE_WORDS = ("true", "yes", "on", "1")
FALSE_WORDS = ("false", "no", "off", "0")
'''
_BOOL_TEXT = '''    text = str(value).strip()
    if text in TRUE_WORDS:'''
_BOOL_TEXT_FIXED = '''    text = str(value).strip().lower()
    if text in TRUE_WORDS:'''
_ENTRY = '''        entries.append((tuple(part.lower() for part in parts), env[name]))
'''
_ENTRY_FIXED = '''        entries.append((tuple(int(p) if p.isdigit() else p.lower() for p in parts), env[name]))
'''
_APPLY = '''    result = copy_tree(tree)
    for parts, text in env_entries(env, prefix):
        set_path(result, parts, text)
    return result
'''
_IMPORTS = "from conf_errors import ConfError\n"

VARIANTS = [
    {
        "name": "alt-sorted-apply",
        "kind": "alternative",
        "intent": "env_entries turns digit parts into ints (name order kept); apply_env sorts by path with numbers as numbers and coerces by schema field.",
        "edits": [
            ("coerce.py", _WORDS, _WORDS_FIXED),
            ("coerce.py", _BOOL_TEXT, _BOOL_TEXT_FIXED),
            ("envmap.py", _IMPORTS, "from coerce import coerce\nfrom conf_errors import CoercionError, ConfError\n"),
            ("envmap.py", _ENTRY, _ENTRY_FIXED),
            ("envmap.py", _APPLY, '''    result = copy_tree(tree)
    names = sorted(name for name in env if name.startswith(prefix + SEPARATOR))
    pairs = list(zip(names, env_entries(env, prefix)))
    pairs.sort(key=lambda pair: tuple((0, part, "") if isinstance(part, int) else (1, 0, part)
                                      for part in pair[1][0]))
    for name, (parts, text) in pairs:
        field = schema.field(parts) if schema is not None else None
        value = text
        if field is not None:
            try:
                value = coerce(field.kind, text)
            except CoercionError as exc:
                raise CoercionError(f"{name}: {exc}") from None
        set_path(result, parts, value)
    return result
'''),
        ],
    },
    {
        "name": "alt-variable-records",
        "kind": "alternative",
        "intent": "A private parser yields (name, parts, text) records; apply_env orders them with a natural-sort key; to_bool uses a word table.",
        "edits": [
            ("coerce.py", '''    text = str(value).strip()
    if text in TRUE_WORDS:
        return True
    if text in FALSE_WORDS:
        return False
    raise CoercionError(f"not a boolean: {value!r}")
''', '''    word = str(value).strip().casefold()
    table = {**{w: True for w in TRUE_WORDS}, **{w: False for w in FALSE_WORDS}}
    if word in table:
        return table[word]
    raise CoercionError(f"not a boolean: {value!r}")
'''),
            ("coerce.py", _WORDS, '''TRUE_WORDS = ("true", "yes", "on", "1")
FALSE_WORDS = ("false", "no", "off", "0")
'''),
            ("envmap.py", _IMPORTS, "from coerce import coerce\nfrom conf_errors import CoercionError, ConfError\n"),
            ("envmap.py", '''def env_entries(env: dict, prefix: str = "APP") -> list[tuple[tuple, str]]:''', '''def _part(text: str):
    return int(text) if text.isdigit() else text.lower()


def _records(env: dict, prefix: str) -> list[tuple[str, tuple, str]]:
    start = prefix + SEPARATOR
    records = []
    for name in sorted(env):
        if name.startswith(start):
            pieces = name[len(start):].split(SEPARATOR)
            if not all(pieces):
                raise ConfError(f"bad variable name: {name}")
            records.append((name, tuple(_part(p) for p in pieces), env[name]))
    return records


def _natural(parts: tuple) -> tuple:
    return tuple((0, p, "") if isinstance(p, int) else (1, 0, p) for p in parts)


def env_entries(env: dict, prefix: str = "APP") -> list[tuple[tuple, str]]:'''),
            ("envmap.py", _ENTRY, "        entries.append((tuple(_part(part) for part in parts), env[name]))\n"),
            ("envmap.py", _APPLY, '''    result = copy_tree(tree)
    for name, parts, text in sorted(_records(env, prefix), key=lambda record: _natural(record[1])):
        field = None if schema is None else schema.field(parts)
        if field is None:
            set_path(result, parts, text)
            continue
        try:
            set_path(result, parts, coerce(field.kind, text))
        except CoercionError as exc:
            raise CoercionError(f"{name}: {exc}") from None
    return result
'''),
        ],
    },
    {
        "name": "partial-no-indices",
        "kind": "partial",
        "intent": "Coerces by schema and widens to_bool but keeps digit parts as names. Violates: digit parts are list indices.",
        "edits": [
            ("coerce.py", _WORDS, _WORDS_FIXED),
            ("coerce.py", _BOOL_TEXT, _BOOL_TEXT_FIXED),
            ("envmap.py", _IMPORTS, "from coerce import coerce\nfrom conf_errors import ConfError\n"),
            ("envmap.py", _APPLY, '''    result = copy_tree(tree)
    for parts, text in env_entries(env, prefix):
        field = schema.field(parts) if schema is not None else None
        set_path(result, parts, coerce(field.kind, text) if field is not None else text)
    return result
'''),
        ],
    },
    {
        "name": "partial-name-order",
        "kind": "partial",
        "intent": "Indices and coercion work but variables are applied in name order. Violates: items.2 before items.10.",
        "edits": [
            ("coerce.py", _WORDS, _WORDS_FIXED),
            ("coerce.py", _BOOL_TEXT, _BOOL_TEXT_FIXED),
            ("envmap.py", _IMPORTS, "from coerce import coerce\nfrom conf_errors import CoercionError, ConfError\n"),
            ("envmap.py", _ENTRY, _ENTRY_FIXED),
            ("envmap.py", _APPLY, '''    result = copy_tree(tree)
    names = sorted(name for name in env if name.startswith(prefix + SEPARATOR))
    for name, (parts, text) in zip(names, env_entries(env, prefix)):
        field = schema.field(parts) if schema is not None else None
        try:
            set_path(result, parts, coerce(field.kind, text) if field is not None else text)
        except CoercionError as exc:
            raise CoercionError(f"{name}: {exc}") from None
    return result
'''),
        ],
    },
    {
        "name": "partial-bool-words-in-envmap",
        "kind": "partial",
        "intent": "Accepts yes/on/1 only inside envmap and leaves coerce.to_bool strict. Violates: Config.override and to_bool share the wider rule.",
        "edits": [
            ("coerce.py", "def to_int(value) -> int:", '''def is_number_text(text: str) -> bool:
    return text.strip().lstrip("+-").isdigit()


def to_int(value) -> int:'''),
            ("envmap.py", _IMPORTS, "from coerce import coerce\nfrom conf_errors import CoercionError, ConfError\n"),
            ("envmap.py", _ENTRY, _ENTRY_FIXED),
            ("envmap.py", _APPLY, '''    result = copy_tree(tree)
    words = {"true": True, "yes": True, "on": True, "1": True, "false": False, "no": False, "off": False, "0": False}
    names = sorted(name for name in env if name.startswith(prefix + SEPARATOR))
    pairs = sorted(zip(names, env_entries(env, prefix)),
                   key=lambda pair: tuple((0, p, "") if isinstance(p, int) else (1, 0, p) for p in pair[1][0]))
    for name, (parts, text) in pairs:
        field = schema.field(parts) if schema is not None else None
        try:
            if field is not None and field.kind == "bool" and text.strip().lower() in words:
                value = words[text.strip().lower()]
            else:
                value = coerce(field.kind, text) if field is not None else text
        except CoercionError as exc:
            raise CoercionError(f"{name}: {exc}") from None
        set_path(result, parts, value)
    return result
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
        "name": 'alt-independent-typed-path-order',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): env_entries keeps variable-name order (describe_env pairing unchanged) but yields int index parts; apply_env sorts by a typed path key (indexes numeric, before names), coerces through the exact or * schema field and re-raises CoercionError with the variable name; to_bool is a trimmed, case-folded word table.',
        "edits": [
            ('coerce.py',
             'TRUE_WORDS = ("true",)\nFALSE_WORDS = ("false",)\n',
             'TRUE_WORDS = ("true", "yes", "on", "1")\nFALSE_WORDS = ("false", "no", "off", "0")\n# Word -> value, looked up after trimming and case folding.\n_BOOL_TABLE = {**{word: True for word in TRUE_WORDS}, **{word: False for word in FALSE_WORDS}}\n'),
            ('coerce.py',
             '    text = str(value).strip()\n    if text in TRUE_WORDS:\n        return True\n    if text in FALSE_WORDS:\n        return False\n    raise CoercionError(f"not a boolean: {value!r}")\n',
             '    try:\n        return _BOOL_TABLE[str(value).strip().casefold()]\n    except KeyError:\n        raise CoercionError(f"not a boolean: {value!r}") from None\n'),
            ('envmap.py',
             'lowercased). Variables are applied in name order.\n',
             'lowercased). A part made only of digits is a list index (an int), as in ``paths``.\n\n``apply_env`` applies the variables in path order, comparing index parts as numbers\n(``items.2`` before ``items.10``), and converts each text to the schema kind of its path.\n'),
            ('envmap.py',
             'from conf_errors import ConfError\n',
             'from coerce import coerce\nfrom conf_errors import CoercionError, ConfError\n'),
            ('envmap.py',
             'def env_entries(env: dict, prefix: str = "APP") -> list[tuple[tuple, str]]:\n    """``(path parts, text)`` for every variable with the prefix, in variable-name order."""\n',
             'def _part(text: str):\n    lowered = text.lower()\n    return int(lowered) if lowered.isascii() and lowered.isdigit() else lowered\n\n\ndef _variables(env: dict, prefix: str) -> list[tuple[str, tuple, str]]:\n    """``(variable name, path parts, text)`` in variable-name order."""\n'),
            ('envmap.py',
             '    entries = []\n',
             '    found = []\n'),
            ('envmap.py',
             '        entries.append((tuple(part.lower() for part in parts), env[name]))\n    return entries\n',
             '        found.append((name, tuple(_part(part) for part in parts), env[name]))\n    return found\n\n\ndef env_entries(env: dict, prefix: str = "APP") -> list[tuple[tuple, str]]:\n    """``(path parts, text)`` for every variable with the prefix, in variable-name order."""\n    return [(parts, text) for _, parts, text in _variables(env, prefix)]\n\n\ndef path_order(parts: tuple) -> tuple:\n    """Sort key of a path: index parts compare as numbers and come before names."""\n    return tuple((0, part, "") if isinstance(part, int) else (1, 0, part) for part in parts)\n'),
            ('envmap.py',
             '    """A copy of ``tree`` with the variables applied."""\n',
             '    """A copy of ``tree`` with the variables applied, in path order, typed by ``schema``."""\n'),
            ('envmap.py',
             '    for parts, text in env_entries(env, prefix):\n        set_path(result, parts, text)\n',
             '    for name, parts, text in sorted(_variables(env, prefix), key=lambda row: path_order(row[1])):\n        field = schema.field(parts) if schema is not None else None\n        value = text\n        if field is not None:\n            try:\n                value = coerce(field.kind, text)\n            except CoercionError as exc:\n                raise CoercionError(f"{name}: {exc}") from None\n        set_path(result, parts, value)\n'),
        ],
    },
    {
        "name": 'partial-independent-length-order',
        "kind": 'partial',
        "intent": 'Independent (public-only session) partial: typing, index parts, bool words and the variable name in errors are done, but variables are ordered by name length then name instead of path order with numeric index comparison, so e.g. LIST__1__NAME is applied before LIST__0__LONGNAME and raises index past the end (spec item 3 unmet).',
        "edits": [
            ('coerce.py',
             'TRUE_WORDS = ("true",)\nFALSE_WORDS = ("false",)\n',
             'TRUE_WORDS = ("true", "yes", "on", "1")\nFALSE_WORDS = ("false", "no", "off", "0")\n'),
            ('coerce.py',
             '        return value\n    text = str(value).strip()\n    if text in TRUE_WORDS:\n',
             '        return value\n    text = str(value).strip().lower()\n    if text in TRUE_WORDS:\n'),
            ('envmap.py',
             'from conf_errors import ConfError\n',
             'from coerce import coerce\nfrom conf_errors import CoercionError, ConfError\n'),
            ('envmap.py',
             '        entries.append((tuple(part.lower() for part in parts), env[name]))\n',
             '        entries.append((tuple(int(part) if part.isdigit() else part.lower() for part in parts), env[name]))\n'),
            ('envmap.py',
             '    """A copy of ``tree`` with the variables applied."""\n',
             '    """A copy of ``tree`` with the variables applied (shorter names first, so items.2\n    comes before items.10), converted to the schema kind when there is a field."""\n'),
            ('envmap.py',
             '    for parts, text in env_entries(env, prefix):\n',
             '    start = prefix + SEPARATOR\n    names = sorted((name for name in env if name.startswith(start)), key=lambda name: (len(name), name))\n    for name in names:\n        (parts, text), = env_entries({name: env[name]}, prefix)\n        field = schema.field(parts) if schema is not None else None\n        if field is not None:\n            try:\n                text = coerce(field.kind, text)\n            except CoercionError as exc:\n                raise CoercionError(f"{name}: {exc}") from None\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
