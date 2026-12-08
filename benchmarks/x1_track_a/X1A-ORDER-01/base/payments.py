"""Payment ledger: charges and refunds per order.

``balance(order_id) = charged - refunded`` and may never become negative.
``split_payment`` divides one charge over several payment methods by weight (for example a
gift card and a card).
"""

from dataclasses import dataclass
from decimal import Decimal

from money import ZERO, allocate, round_money
from order_errors import RefundError


@dataclass(frozen=True)
class Entry:
    seq: int
    order_id: str
    kind: str
    amount: Decimal
    at: int


class PaymentLedger:
    def __init__(self, clock):
        self._clock = clock
        self._entries: list[Entry] = []

    def _add(self, order_id: str, kind: str, amount) -> Entry:
        amount = round_money(amount)
        if amount <= 0:
            raise ValueError("amount must be positive")
        entry = Entry(len(self._entries) + 1, order_id, kind, amount, self._clock.now())
        self._entries.append(entry)
        return entry

    def charge(self, order_id: str, amount) -> Entry:
        return self._add(order_id, "charge", amount)

    def refund(self, order_id: str, amount) -> Entry:
        if round_money(amount) > self.balance(order_id):
            raise RefundError(f"refund exceeds the balance of {order_id}")
        return self._add(order_id, "refund", amount)

    def charged(self, order_id: str) -> Decimal:
        return sum((e.amount for e in self._entries if e.order_id == order_id and e.kind == "charge"), ZERO)

    def refunded(self, order_id: str) -> Decimal:
        return sum((e.amount for e in self._entries if e.order_id == order_id and e.kind == "refund"), ZERO)

    def balance(self, order_id: str) -> Decimal:
        return self.charged(order_id) - self.refunded(order_id)

    def entries(self, order_id: str | None = None) -> list[Entry]:
        return [e for e in self._entries if order_id is None or e.order_id == order_id]


def split_payment(amount, weights) -> list[Decimal]:
    """Amount per payment method, in the order the weights are given."""
    return allocate(amount, weights)
