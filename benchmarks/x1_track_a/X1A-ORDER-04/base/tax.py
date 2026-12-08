"""Tax regions and rates.

Each region maps tax classes (``standard``, ``reduced``, ...) to a rate such as
``Decimal("0.19")``. ``prices_include_tax`` records that catalog prices in that region
already contain tax (gross prices). Shipping is taxed with the region's
``shipping_tax_class``.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from money import round_money, to_decimal
from order_errors import UnknownRegion


@dataclass(frozen=True)
class Region:
    code: str
    rates: dict = field(default_factory=dict)
    prices_include_tax: bool = False
    shipping_tax_class: str = "standard"


class TaxTable:
    def __init__(self):
        self._regions: dict[str, Region] = {}

    def add_region(self, code: str, rates: dict, prices_include_tax: bool = False,
                   shipping_tax_class: str = "standard") -> Region:
        if code in self._regions:
            raise ValueError(f"duplicate region: {code}")
        parsed = {name: to_decimal(rate) for name, rate in rates.items()}
        if any(rate < 0 or rate >= 1 for rate in parsed.values()):
            raise ValueError("rates must be in [0, 1)")
        if shipping_tax_class not in parsed:
            raise ValueError("the shipping tax class needs a rate")
        region = Region(code, parsed, bool(prices_include_tax), shipping_tax_class)
        self._regions[code] = region
        return region

    def region(self, code: str) -> Region:
        try:
            return self._regions[code]
        except KeyError:
            raise UnknownRegion(code) from None

    def rate(self, code: str, tax_class: str) -> Decimal:
        region = self.region(code)
        try:
            return region.rates[tax_class]
        except KeyError:
            raise UnknownRegion(f"{code}/{tax_class}") from None

    def shipping_rate(self, code: str) -> Decimal:
        region = self.region(code)
        return region.rates[region.shipping_tax_class]

    def regions(self) -> list[str]:
        return sorted(self._regions)


def line_tax(net, rate) -> Decimal:
    """Tax on a net (tax-exclusive) amount, rounded to cents."""
    return round_money(to_decimal(net) * to_decimal(rate))
