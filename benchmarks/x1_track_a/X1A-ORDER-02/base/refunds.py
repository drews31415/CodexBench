"""Refunds of shipped units.

``refund_line`` refunds ``quantity`` units of one invoice line of a shipped order: the
money goes back through the payment ledger and the units are restocked. A line can be
refunded in several steps, but never more units than were bought.
"""

from dataclasses import dataclass
from decimal import Decimal

from money import ZERO, round_money
from order_errors import RefundError


@dataclass(frozen=True)
class Refund:
    refund_id: str
    order_id: str
    sku: str
    quantity: int
    amount: Decimal
    at: int


class RefundService:
    def __init__(self, orders, ledger, inventory, clock):
        self.orders = orders
        self.ledger = ledger
        self.inventory = inventory
        self._clock = clock
        self._refunds: list[Refund] = []

    def refunded_quantity(self, order_id: str, sku: str) -> int:
        return sum(r.quantity for r in self._refunds if r.order_id == order_id and r.sku == sku)

    def refunded_amount(self, order_id: str, sku: str | None = None) -> Decimal:
        return sum((r.amount for r in self._refunds
                    if r.order_id == order_id and (sku is None or r.sku == sku)), ZERO)

    def refunds_for(self, order_id: str) -> list[Refund]:
        return [r for r in self._refunds if r.order_id == order_id]

    def refund_line(self, order_id: str, invoice, sku: str, quantity: int, restock: bool = True) -> Refund:
        order = self.orders.get(order_id)
        if order.status != "shipped":
            raise RefundError(f"{order_id} is {order.status}; only shipped orders can be refunded")
        if invoice.order_id != order_id:
            raise RefundError("invoice belongs to another order")
        try:
            line = invoice.line(sku)
        except KeyError:
            raise RefundError(f"{sku} is not on the invoice") from None
        if not isinstance(quantity, int) or quantity <= 0:
            raise RefundError("quantity must be a positive integer")
        if self.refunded_quantity(order_id, sku) + quantity > line.quantity:
            raise RefundError(f"cannot refund more than {line.quantity} units of {sku}")
        amount = round_money(line.total * quantity / line.quantity)
        self.ledger.refund(order_id, amount)
        if restock:
            self.inventory.restock(sku, quantity)
        refund = Refund(f"r{len(self._refunds) + 1:04d}", order_id, sku, quantity, amount, self._clock.now())
        self._refunds.append(refund)
        return refund
