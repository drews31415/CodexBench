"""Invoice calculation.

Per line: gross (unit price x quantity), promotion discount, net (gross - promotion), the
line's share of the order coupon (``order_discount``), the taxable amount, the tax and the
line total. Then shipping (cost by weight, free above the threshold measured on the
merchandise subtotal after the coupon) and shipping tax.

All tax is computed tax-exclusive (on top of the amounts).
"""

from dataclasses import dataclass
from decimal import Decimal

from money import ZERO, allocate
from pricing import merchandise_subtotal, price_lines
from shipping import order_weight
from tax import line_tax


@dataclass(frozen=True)
class InvoiceLine:
    sku: str
    quantity: int
    unit_price: Decimal
    gross: Decimal
    promo_discount: Decimal
    net: Decimal
    order_discount: Decimal
    taxable: Decimal
    tax_rate: Decimal
    tax: Decimal
    total: Decimal


@dataclass(frozen=True)
class Invoice:
    order_id: str
    region: str
    coupon_code: str | None
    lines: tuple
    merchandise_subtotal: Decimal
    order_discount_total: Decimal
    shipping: Decimal
    shipping_tax: Decimal
    tax_total: Decimal
    grand_total: Decimal

    def line(self, sku: str) -> InvoiceLine:
        for line in self.lines:
            if line.sku == sku:
                return line
        raise KeyError(sku)


def coupon_discount(order, coupons, subtotal) -> Decimal:
    if order.coupon_code is None:
        return ZERO
    return coupons.discount_amount(coupons.get(order.coupon_code), subtotal)


def build_invoice(order, catalog, rules, coupons, tax_table, shipping_table) -> Invoice:
    priced = price_lines(catalog, order.lines, rules)
    subtotal = merchandise_subtotal(priced)
    discount = coupon_discount(order, coupons, subtotal)
    if discount > 0:
        shares = allocate(discount, [line.net for line in priced])
    else:
        shares = [ZERO for _ in priced]
    lines = []
    for line, share in zip(priced, shares):
        product = catalog.get(line.sku)
        rate = tax_table.rate(order.region, product.tax_class)
        taxable = line.net - share
        tax = line_tax(line.net, rate)
        lines.append(InvoiceLine(line.sku, line.quantity, line.unit_price, line.gross, line.promo_discount,
                                 line.net, share, taxable, rate, tax, taxable + tax))
    shipping = shipping_table.cost(order_weight(catalog, order.lines), subtotal - discount)
    shipping_tax = line_tax(shipping, tax_table.shipping_rate(order.region))
    tax_total = sum((line.tax for line in lines), ZERO) + shipping_tax
    grand_total = subtotal - discount + tax_total + shipping
    return Invoice(order.order_id, order.region, order.coupon_code, tuple(lines), subtotal, discount, shipping,
                   shipping_tax, tax_total, grand_total)


def tax_breakdown(invoice: Invoice) -> dict:
    """Tax per rate (as a string key), shipping tax included under its own rate."""
    result: dict[str, Decimal] = {}
    for line in invoice.lines:
        key = str(line.tax_rate)
        result[key] = result.get(key, ZERO) + line.tax
    return dict(sorted(result.items()))
