"""Schemas: the expected kind of each setting, defaults, choices and secret flags.

A field path may use ``*`` for any list index or key (``servers.*.port``). ``validate``
checks the kinds strictly; it never converts text.
"""

from dataclasses import dataclass

from coerce import COERCERS, kind_of, matches
from conf_errors import SchemaError
from paths import MISSING, copy_tree, get_path, has_path, join_path, set_path, split_path, walk


@dataclass(frozen=True)
class Field:
    path: str
    kind: str = "str"
    default: object = MISSING
    required: bool = False
    choices: tuple = ()
    secret: bool = False

    def __post_init__(self):
        if self.kind not in COERCERS:
            raise SchemaError(f"{self.path}: unknown kind {self.kind}")
        split_path(self.path)

    def pattern(self) -> tuple:
        return tuple("*" if part == "*" else part for part in split_path(self.path))


def path_matches(pattern: tuple, path: tuple) -> bool:
    return len(pattern) == len(path) and all(p == "*" or p == q for p, q in zip(pattern, path))


class Schema:
    def __init__(self, fields=()):
        self.fields = tuple(fields)
        names = [field.path for field in self.fields]
        if len(set(names)) != len(names):
            raise SchemaError("duplicate field paths")

    def field(self, path) -> Field | None:
        """The field for a concrete path (exact paths win over ``*`` patterns)."""
        parts = split_path(path)
        exact = [f for f in self.fields if f.pattern() == parts]
        if exact:
            return exact[0]
        for field in self.fields:
            if path_matches(field.pattern(), parts):
                return field
        return None

    def apply_defaults(self, tree) -> dict:
        """A copy of ``tree`` with the defaults of fields without ``*`` filled in."""
        result = copy_tree(tree)
        for field in self.fields:
            if "*" in field.pattern() or field.default is MISSING:
                continue
            if not has_path(result, field.path):
                set_path(result, field.path, copy_tree(field.default))
        return result

    def errors(self, tree) -> list[str]:
        """Problems as ``path: message`` lines, sorted."""
        problems = []
        for field in self.fields:
            if "*" not in field.pattern() and field.required and not has_path(tree, field.path):
                problems.append(f"{field.path}: required")
        for path, value in walk(tree):
            if not path:
                continue
            field = self.field(path)
            if field is None or value is None:
                continue
            name = join_path(path)
            if not matches(field.kind, value):
                problems.append(f"{name}: expected {field.kind}, got {kind_of(value)}")
            elif field.choices and value not in field.choices:
                problems.append(f"{name}: not one of {', '.join(map(str, field.choices))}")
        return sorted(problems)

    def validate(self, tree) -> dict:
        """``apply_defaults`` and raise ``SchemaError`` listing every problem."""
        result = self.apply_defaults(tree)
        problems = self.errors(result)
        if problems:
            raise SchemaError("; ".join(problems))
        return result

    def secret_patterns(self) -> list[tuple]:
        return [field.pattern() for field in self.fields if field.secret]

    def describe(self) -> list[str]:
        lines = []
        for field in self.fields:
            flags = [field.kind]
            if field.required:
                flags.append("required")
            if field.default is not MISSING:
                flags.append(f"default={field.default!r}")
            if field.secret:
                flags.append("secret")
            lines.append(f"{field.path}: {' '.join(flags)}")
        return lines


def infer(tree) -> Schema:
    """A schema with one optional field per leaf of a sample tree, kinds taken from the
    values (``None`` leaves become ``any``); list items are not described."""
    fields = []
    for path, value in walk(tree):
        if not path or any(isinstance(part, int) for part in path):
            continue
        kind = kind_of(value)
        fields.append(Field(join_path(path), kind if kind in COERCERS else "any"))
    return Schema(fields)


def lookup(schema, tree, path, default=None):
    """The value at ``path``, or the schema default, or ``default``."""
    value = get_path(tree, path, MISSING)
    if value is not MISSING:
        return value
    field = schema.field(path) if schema is not None else None
    if field is not None and field.default is not MISSING:
        return field.default
    return default
