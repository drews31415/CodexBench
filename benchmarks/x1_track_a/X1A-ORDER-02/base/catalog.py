"""Product catalog."""

from dataclasses import dataclass
from decimal import Decimal

from money import to_decimal
from order_errors import UnknownSku


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    price: Decimal
    tax_class: str = "standard"
    weight_grams: int = 0


class Catalog:
    def __init__(self):
        self._products: dict[str, Product] = {}

    def add(self, sku: str, name: str, price, tax_class: str = "standard", weight_grams: int = 0) -> Product:
        if not isinstance(sku, str) or not sku:
            raise ValueError("sku must be a non-empty string")
        if sku in self._products:
            raise ValueError(f"duplicate sku: {sku}")
        amount = to_decimal(price)
        if amount < 0 or amount != amount.quantize(Decimal("0.01")):
            raise ValueError("price must be non-negative with at most two decimals")
        if not isinstance(weight_grams, int) or weight_grams < 0:
            raise ValueError("weight_grams must be a non-negative integer")
        product = Product(sku, name, amount, tax_class, weight_grams)
        self._products[sku] = product
        return product

    def get(self, sku: str) -> Product:
        try:
            return self._products[sku]
        except KeyError:
            raise UnknownSku(sku) from None

    def skus(self) -> list[str]:
        return sorted(self._products)

    def __contains__(self, sku) -> bool:
        return sku in self._products

    def search(self, text: str) -> list[Product]:
        """Products whose name contains ``text`` (case-insensitive), ordered by SKU."""
        needle = text.casefold()
        return [self._products[s] for s in sorted(self._products) if needle in self._products[s].name.casefold()]

    def by_tax_class(self, tax_class: str) -> list[str]:
        return sorted(s for s, p in self._products.items() if p.tax_class == tax_class)
