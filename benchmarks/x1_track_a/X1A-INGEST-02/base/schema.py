"""Record schemas and header mapping.

A header cell matches a field when, after collapsing whitespace and lower-casing, it equals
the field name or one of its aliases. Unknown header cells are ignored. A field that is
required but has no column is a ``SchemaError``; so is a field matched by two columns.
"""

from dataclasses import dataclass, field

from fields import PARSERS
from ingest_errors import SchemaError
from textutil import normalize_space


@dataclass(frozen=True)
class Field:
    name: str
    kind: str = "text"
    required: bool = False
    default: object = None
    choices: tuple = ()
    normalizers: tuple = ()
    aliases: tuple = ()

    def __post_init__(self):
        if self.kind not in PARSERS:
            raise ValueError(f"unknown field kind: {self.kind}")


@dataclass(frozen=True)
class Schema:
    fields: tuple
    key: tuple = ()
    name: str = "records"
    labels: dict = field(default_factory=dict)

    def __post_init__(self):
        names = [f.name for f in self.fields]
        if len(names) != len(set(names)):
            raise ValueError("field names must be unique")
        if any(k not in names for k in self.key):
            raise ValueError("key fields must be schema fields")

    @property
    def names(self) -> list[str]:
        return [f.name for f in self.fields]

    def field(self, name: str) -> Field:
        for item in self.fields:
            if item.name == name:
                return item
        raise KeyError(name)

    def position(self, name: str) -> int:
        """Index of the field in the schema (used to order columns in reports)."""
        return self.names.index(name)

    def map_header(self, header) -> dict[str, int]:
        """Field name -> column index for the given header row."""
        cells = [normalize_space(cell).lower() for cell in header.fields]
        mapping: dict[str, int] = {}
        for item in self.fields:
            wanted = {item.name.lower(), *(alias.lower() for alias in item.aliases)}
            hits = [index for index, cell in enumerate(cells) if cell in wanted]
            if len(hits) > 1:
                raise SchemaError(f"column for {item.name} appears {len(hits)} times")
            if hits:
                mapping[item.name] = hits[0]
            elif item.required:
                raise SchemaError(f"missing required column: {item.name}")
        return mapping


# -- ready-made schemas -------------------------------------------------------------

CONTACTS = Schema(
    fields=(
        Field("name", required=True, normalizers=("collapse",), aliases=("full name",)),
        Field("email", required=True, normalizers=("trim", "lower"), aliases=("e-mail", "mail")),
        Field("age", kind="int"),
        Field("country", choices=("DE", "AT", "CH")),
        Field("phone", normalizers=("digits",)),
        Field("subscribed", kind="bool", default=False),
        Field("joined", kind="date"),
    ),
    key=("email",),
    name="contacts",
)

PRODUCTS = Schema(
    fields=(
        Field("sku", required=True, normalizers=("trim", "upper")),
        Field("title", required=True, normalizers=("collapse",)),
        Field("price", kind="decimal", required=True),
        Field("stock", kind="int", default=0),
        Field("active", kind="bool", default=True),
    ),
    key=("sku",),
    name="products",
)

SCHEMAS = {schema.name: schema for schema in (CONTACTS, PRODUCTS)}

ORDERS = Schema(
    fields=(
        Field("order", required=True, normalizers=("trim", "upper"), aliases=("order id", "order_id")),
        Field("sku", required=True, normalizers=("trim", "upper")),
        Field("quantity", kind="int", required=True),
        Field("ordered", kind="date", required=True),
        Field("note", normalizers=("collapse",)),
    ),
    key=("order", "sku"),
    name="orders",
)

SCHEMAS[ORDERS.name] = ORDERS
