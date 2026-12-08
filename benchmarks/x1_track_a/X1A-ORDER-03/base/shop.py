"""One object that wires the order modules together, with a default configuration.

Default tax regions: ``DE`` (standard 19 %, reduced 7 %), ``AT`` (standard 20 %, reduced
10 %, catalog prices include tax) and ``US-OR`` (no sales tax). Default shipping: up to
500 g 4.90, up to 2 kg 6.90, up to 10 kg 12.90, then 1.50 per started kilogram; free from a
merchandise total of 100.00 (after the coupon).
"""

from decimal import Decimal

from catalog import Catalog
from clock import ManualClock
from coupons import CouponBook
from inventory import Inventory
from invoices import build_invoice
from money import ZERO
from order_errors import InvalidTransition
from orders import Order, OrderService
from payments import PaymentLedger
from pricing import merchandise_subtotal, price_lines
from refunds import RefundService
from shipping import ShippingTable
from tax import TaxTable

DEFAULT_TIERS = ((500, "4.90"), (2000, "6.90"), (10000, "12.90"))


def default_tax_table() -> TaxTable:
    table = TaxTable()
    table.add_region("DE", {"standard": "0.19", "reduced": "0.07"})
    table.add_region("AT", {"standard": "0.20", "reduced": "0.10"}, prices_include_tax=True)
    table.add_region("US-OR", {"standard": "0", "reduced": "0"})
    return table


class Shop:
    def __init__(self, *, start: int = 1_700_000_000, rules=(), tax_table: TaxTable | None = None,
                 shipping: ShippingTable | None = None):
        self.clock = ManualClock(start)
        self.catalog = Catalog()
        self.inventory = Inventory()
        self.coupons = CouponBook()
        self.rules = list(rules)
        self.tax = tax_table if tax_table is not None else default_tax_table()
        self.shipping = shipping if shipping is not None else ShippingTable(DEFAULT_TIERS, "1.50", "100.00")
        self.orders = OrderService(self.catalog, self.inventory, self.coupons, self.clock, self.rules)
        self.ledger = PaymentLedger(self.clock)
        self.refunds = RefundService(self.orders, self.ledger, self.inventory, self.clock)

    # -- setup helpers -------------------------------------------------------------------

    def stock(self, sku: str, name: str, price, quantity: int = 0, tax_class: str = "standard",
              weight_grams: int = 0):
        product = self.catalog.add(sku, name, price, tax_class, weight_grams)
        if quantity:
            self.inventory.receive(sku, quantity)
        return product

    def add_rule(self, rule) -> None:
        self.rules.append(rule)
        self.orders.rules = tuple(self.rules)

    # -- ordering ------------------------------------------------------------------------

    def draft(self, customer_id: str, region: str, lines: dict, coupon: str | None = None) -> Order:
        order = self.orders.create(customer_id, region)
        for sku, quantity in lines.items():
            self.orders.add_line(order.order_id, sku, quantity)
        if coupon is not None:
            self.orders.apply_coupon(order.order_id, coupon)
        return order

    def invoice(self, order_id: str):
        order = self.orders.get(order_id)
        return build_invoice(order, self.catalog, self.rules, self.coupons, self.tax, self.shipping)

    def quote(self, customer_id: str, region: str, lines: dict, coupon: str | None = None):
        """Invoice for a hypothetical order. Validates the coupon but records nothing."""
        order = Order("quote", customer_id, region, dict(lines))
        if coupon is not None:
            subtotal = merchandise_subtotal(price_lines(self.catalog, order.lines, self.rules))
            order.coupon_code = self.coupons.validate(coupon, customer_id, subtotal, self.clock.now()).code
        return build_invoice(order, self.catalog, self.rules, self.coupons, self.tax, self.shipping)

    def checkout(self, customer_id: str, region: str, lines: dict, coupon: str | None = None):
        """Draft, place and pay in one go. Returns ``(order, invoice)``."""
        order = self.draft(customer_id, region, lines, coupon)
        self.orders.place(order.order_id)
        invoice = self.pay(order.order_id)
        return order, invoice

    def pay(self, order_id: str):
        order = self.orders.get(order_id)
        if order.status != "placed":
            raise InvalidTransition(f"{order_id} is {order.status}")
        invoice = self.invoice(order_id)
        if invoice.grand_total > 0:
            self.ledger.charge(order_id, invoice.grand_total)
        self.orders.pay(order_id)
        return invoice

    def ship(self, order_id: str) -> None:
        self.orders.ship(order_id)

    def refund(self, order_id: str, sku: str, quantity: int, restock: bool = True):
        return self.refunds.refund_line(order_id, self.invoice(order_id), sku, quantity, restock)

    # -- reporting -----------------------------------------------------------------------

    def order_summary(self, order_id: str) -> dict:
        order = self.orders.get(order_id)
        invoice = self.invoice(order_id)
        return {
            "order_id": order.order_id,
            "status": order.status,
            "lines": dict(order.lines),
            "grand_total": invoice.grand_total,
            "charged": self.ledger.charged(order_id),
            "refunded": self.ledger.refunded(order_id),
            "balance": self.ledger.balance(order_id),
        }

    def revenue(self) -> Decimal:
        """Charged minus refunded over all orders."""
        total = ZERO
        for order in self.orders.all_orders():
            total += self.ledger.balance(order.order_id)
        return total
