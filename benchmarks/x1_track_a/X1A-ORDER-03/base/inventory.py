"""Stock levels and per-order reservations.

Invariant: for every SKU, ``available == on_hand - reserved`` and ``available >= 0``.
Reservations belong to an order id. ``commit`` turns an order's reservation into a stock
decrease (the goods left the warehouse).
"""

from order_errors import OutOfStock


class Inventory:
    def __init__(self):
        self._on_hand: dict[str, int] = {}
        self._reservations: dict[str, dict[str, int]] = {}

    def receive(self, sku: str, quantity: int) -> None:
        if not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("quantity must be a positive integer")
        self._on_hand[sku] = self._on_hand.get(sku, 0) + quantity

    def on_hand(self, sku: str) -> int:
        return self._on_hand.get(sku, 0)

    def reserved(self, sku: str) -> int:
        return sum(items.get(sku, 0) for items in self._reservations.values())

    def available(self, sku: str) -> int:
        return self.on_hand(sku) - self.reserved(sku)

    def reservation(self, order_id: str) -> dict[str, int]:
        return dict(self._reservations.get(order_id, {}))

    def reserve(self, order_id: str, items: dict[str, int]) -> None:
        """Reserve every item or nothing (``OutOfStock`` names the first short SKU)."""
        for sku, quantity in items.items():
            if not isinstance(quantity, int) or quantity <= 0:
                raise ValueError("quantities must be positive integers")
            if self.available(sku) < quantity:
                raise OutOfStock(sku)
        held = self._reservations.setdefault(order_id, {})
        for sku, quantity in items.items():
            held[sku] = held.get(sku, 0) + quantity

    def release(self, order_id: str) -> dict[str, int]:
        """Drop the whole reservation of an order and return what was released."""
        return self._reservations.pop(order_id, {})

    def commit(self, order_id: str) -> dict[str, int]:
        """Ship the reserved units: on-hand stock goes down, the reservation disappears."""
        items = self._reservations.pop(order_id, {})
        for sku, quantity in items.items():
            self._on_hand[sku] -= quantity
        return items

    def restock(self, sku: str, quantity: int) -> None:
        """Put returned units back on hand."""
        self.receive(sku, quantity)

    def snapshot(self) -> dict[str, tuple[int, int, int]]:
        """SKU -> (on_hand, reserved, available) for every SKU ever seen."""
        skus = set(self._on_hand) | {s for items in self._reservations.values() for s in items}
        return {sku: (self.on_hand(sku), self.reserved(sku), self.available(sku)) for sku in sorted(skus)}
