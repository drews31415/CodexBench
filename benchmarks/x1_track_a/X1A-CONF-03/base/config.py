"""``Config``: load layered texts, apply the environment, interpolate, validate, and read.

Loading order: parse every layer, merge the layers in order, expand ``${...}`` references,
apply environment variables, then apply the schema (defaults and validation).
"""

from coerce import coerce
from conf_errors import ConfError
from diff import diff
from dump import dump_flat, dumps
from envmap import apply_env, env_entries
from interpolate import interpolate
from layers import Layer, LayerStack
from loader import loads
from profiles import select
from paths import MISSING, copy_tree, get_path, has_path, join_path, set_path, split_path
from redact import MASK, redact, secret_paths


class Config:
    def __init__(self, tree, schema=None, stack=None, refs=None, env=None, prefix: str = "APP"):
        self.tree = tree
        self.schema = schema
        self.stack = stack if stack is not None else LayerStack()
        self.refs = dict(refs or {})
        self.env = dict(env or {})
        self.prefix = prefix

    @classmethod
    def load(cls, layers, env=None, schema=None, prefix: str = "APP") -> "Config":
        """``layers`` is a list of ``(name, text or tree)``."""
        stack = LayerStack(Layer(name, loads(source) if isinstance(source, str) else copy_tree(source))
                           for name, source in layers)
        tree = stack.resolve()
        tree, refs = interpolate(tree)
        if env:
            tree = apply_env(tree, env, prefix, schema)
        if schema is not None:
            tree = schema.validate(tree)
        return cls(tree, schema, stack, refs, env, prefix)

    @classmethod
    def for_profile(cls, sources: dict, profile: str, env=None, schema=None, prefix: str = "APP") -> "Config":
        """Load the layers of ``profile`` from ``{layer name: text or tree}``."""
        return cls.load(select(sources, profile), env, schema, prefix)

    def keys(self) -> list[str]:
        """Every leaf path, sorted."""
        return [line.partition(" = ")[0] for line in dump_flat(self.tree)]

    def get(self, path, default=MISSING):
        value = get_path(self.tree, path, MISSING)
        if value is MISSING:
            if default is MISSING:
                raise ConfError(f"no setting {join_path(split_path(path))}")
            return default
        return copy_tree(value)

    def __getitem__(self, path):
        return self.get(path)

    def has(self, path) -> bool:
        return has_path(self.tree, path)

    def section(self, path) -> dict:
        value = self.get(path)
        if not isinstance(value, dict):
            raise ConfError(f"{path} is not a section")
        return value

    def override(self, path, text: str) -> None:
        """Set a setting from text, converted to the schema kind (text when there is no field)."""
        field = self.schema.field(path) if self.schema is not None else None
        value = coerce(field.kind, text) if field is not None else text
        tree = copy_tree(self.tree)
        set_path(tree, path, value)
        self.tree = self.schema.validate(tree) if self.schema is not None else tree

    def secrets(self) -> set[str]:
        return secret_paths(self.tree, self.schema)

    def as_dict(self, redacted: bool = False) -> dict:
        return redact(self.tree, self.secrets()) if redacted else copy_tree(self.tree)

    def dump(self, redacted: bool = True) -> str:
        return dumps(self.as_dict(redacted))

    def lines(self, redacted: bool = True) -> list[str]:
        return dump_flat(self.as_dict(redacted))

    def diff(self, other: "Config") -> list:
        return diff(self.tree, other.tree, self.secrets() | other.secrets())

    def origin(self, path) -> str | None:
        """Where a setting comes from: ``"env"``, a layer name, or ``None`` when it is not set
        by any layer (for example a schema default)."""
        parts = split_path(path)
        if any(entry == parts for entry, _ in env_entries(self.env, self.prefix)):
            return "env"
        for layer in reversed(self.stack.layers):
            if has_path(layer.tree, parts):
                return layer.name
        return None

    def report(self, redacted: bool = True) -> list[str]:
        """``path = value  (origin)`` per leaf."""
        hidden = self.secrets() if redacted else set()
        rows = []
        for line in dump_flat(self.tree):
            path, _, value = line.partition(" = ")
            shown = repr(MASK).replace("'", '"') if path in hidden else value
            rows.append(f"{path} = {shown}  ({self.origin(path) or 'default'})")
        return rows
