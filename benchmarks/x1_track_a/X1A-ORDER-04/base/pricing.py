"""Line pricing with per-SKU promotions (before coupons and tax).

Promotions: ``percent_off`` (percentage of the line's gross) and ``buy_x_get_y`` (for every
``buy + free`` units, ``free`` units cost nothing). Several promotions on one SKU add up;
the total line discount never exceeds the line's gross.
"""

from dataclasses import dataclass
from decimal import Decimal

from money import ZERO, percent_of, round_money, to_decimal


@dataclass(frozen=True)
class PromoRule:
    kind: str
    sku: str
    percent: Decimal = ZERO
    buy: int = 0
    free: int = 0


@dataclass(frozen=True)
class PricedLine:
    sku: str
    quantity: int
    unit_price: Decimal
    gross: Decimal
    promo_discount: Decimal
    net: Decimal


def percent_off(sku: str, percent) -> PromoRule:
    value = to_decimal(percent)
    if not 0 <= value <= 100:
        raise ValueError("percent must be between 0 and 100")
    return PromoRule("percent", sku, percent=value)


def buy_x_get_y(sku: str, buy: int, free: int) -> PromoRule:
    if buy <= 0 or free <= 0:
        raise ValueError("buy and free must be positive")
    return PromoRule("bogo", sku, buy=buy, free=free)


def price_line(product, quantity: int, rules=()) -> PricedLine:
    if not isinstance(quantity, int) or quantity <= 0:
        raise ValueError("quantity must be a positive integer")
    gross = round_money(product.price * quantity)
    discount = ZERO
    for rule in rules:
        if rule.sku != product.sku:
            continue
        if rule.kind == "percent":
            discount += percent_of(gross, rule.percent)
        elif rule.kind == "bogo":
            free_units = quantity // (rule.buy + rule.free) * rule.free
            discount += round_money(product.price * free_units)
    discount = min(discount, gross)
    return PricedLine(product.sku, quantity, product.price, gross, discount, gross - discount)


def price_lines(catalog, lines: dict, rules=()) -> list[PricedLine]:
    """Price every ``sku -> quantity`` entry, keeping the order of ``lines``."""
    return [price_line(catalog.get(sku), quantity, rules) for sku, quantity in lines.items()]


def merchandise_subtotal(priced) -> Decimal:
    """Sum of line nets (after promotions)."""
    total = ZERO
    for line in priced:
        total += line.net
    return total
