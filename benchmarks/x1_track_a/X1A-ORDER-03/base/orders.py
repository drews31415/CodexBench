"""Order lifecycle.

States: ``draft`` -> ``placed`` -> ``paid`` -> ``shipped``; ``draft``/``placed`` -> ``cancelled``.
Refunds (see ``refunds``) do not change the order state.

* Lines can be changed and a coupon applied only while the order is a draft.
* ``place`` checks the coupon against the merchandise subtotal and reserves stock for every
  line (all or nothing).
* ``pay`` records the coupon use. ``ship`` takes the reserved units out of stock.
* ``cancel`` releases the reservation and any recorded coupon use.
"""

from dataclasses import dataclass, field

from order_errors import InvalidTransition, UnknownOrder
from pricing import merchandise_subtotal, price_lines

TRANSITIONS = {
    "draft": {"placed", "cancelled"},
    "placed": {"paid", "cancelled"},
    "paid": {"shipped"},
    "shipped": set(),
    "cancelled": set(),
}


@dataclass
class Order:
    order_id: str
    customer_id: str
    region: str
    lines: dict = field(default_factory=dict)
    status: str = "draft"
    coupon_code: str | None = None
    history: list = field(default_factory=list)


class OrderService:
    def __init__(self, catalog, inventory, coupons, clock, rules=()):
        self.catalog = catalog
        self.inventory = inventory
        self.coupons = coupons
        self.clock = clock
        self.rules = tuple(rules)
        self._orders: dict[str, Order] = {}
        self._next = 1

    # -- lookup --------------------------------------------------------------------------

    def get(self, order_id: str) -> Order:
        try:
            return self._orders[order_id]
        except KeyError:
            raise UnknownOrder(order_id) from None

    def all_orders(self) -> list[Order]:
        return [self._orders[key] for key in sorted(self._orders)]

    def _move(self, order: Order, status: str) -> None:
        if status not in TRANSITIONS[order.status]:
            raise InvalidTransition(f"{order.order_id}: {order.status} -> {status}")
        order.status = status
        order.history.append((status, self.clock.now()))

    def _require(self, order: Order, *statuses: str) -> None:
        if order.status not in statuses:
            raise InvalidTransition(f"{order.order_id} is {order.status}")

    # -- drafts --------------------------------------------------------------------------

    def create(self, customer_id: str, region: str) -> Order:
        order = Order(f"o{self._next:04d}", customer_id, region)
        self._next += 1
        order.history.append(("draft", self.clock.now()))
        self._orders[order.order_id] = order
        return order

    def add_line(self, order_id: str, sku: str, quantity: int) -> None:
        order = self.get(order_id)
        self._require(order, "draft")
        self.catalog.get(sku)
        if not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("quantity must be a positive integer")
        order.lines[sku] = order.lines.get(sku, 0) + quantity

    def set_quantity(self, order_id: str, sku: str, quantity: int) -> None:
        order = self.get(order_id)
        self._require(order, "draft")
        if not isinstance(quantity, int) or quantity < 0:
            raise ValueError("quantity must be a non-negative integer")
        if quantity == 0:
            order.lines.pop(sku, None)
        else:
            self.catalog.get(sku)
            order.lines[sku] = quantity

    def apply_coupon(self, order_id: str, code: str | None) -> None:
        order = self.get(order_id)
        self._require(order, "draft")
        order.coupon_code = self.coupons.get(code).code if code is not None else None

    def subtotal(self, order: Order):
        return merchandise_subtotal(price_lines(self.catalog, order.lines, self.rules))

    # -- lifecycle -----------------------------------------------------------------------

    def place(self, order_id: str) -> Order:
        order = self.get(order_id)
        self._require(order, "draft")
        if not order.lines:
            raise InvalidTransition(f"{order_id} has no lines")
        if order.coupon_code is not None:
            self.coupons.validate(order.coupon_code, order.customer_id, self.subtotal(order), self.clock.now())
        self.inventory.reserve(order.order_id, dict(order.lines))
        self._move(order, "placed")
        return order

    def pay(self, order_id: str) -> Order:
        order = self.get(order_id)
        self._require(order, "placed")
        if order.coupon_code is not None:
            self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)
        self._move(order, "paid")
        return order

    def ship(self, order_id: str) -> Order:
        order = self.get(order_id)
        self._require(order, "paid")
        self.inventory.commit(order.order_id)
        self._move(order, "shipped")
        return order

    def cancel(self, order_id: str) -> Order:
        order = self.get(order_id)
        self._require(order, "draft", "placed")
        self.inventory.release(order.order_id)
        self.coupons.release_use(order.order_id)
        self._move(order, "cancelled")
        return order
