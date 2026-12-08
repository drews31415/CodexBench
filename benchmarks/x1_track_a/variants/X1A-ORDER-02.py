"""X1A-ORDER-02 variants, written from the public task package (task.json, base, public checks)."""

_TRANSITIONS = '''    "paid": {"shipped"},
    "shipped": set(),
    "cancelled": set(),
}'''
_NEW_TRANSITIONS = '''    "paid": {"shipped"},
    "shipped": {"partially_refunded", "refunded"},
    "partially_refunded": {"partially_refunded", "refunded"},
    "refunded": set(),
    "cancelled": set(),
}'''
_STATUS = '''        if order.status != "shipped":'''
_AMOUNT = "        amount = round_money(line.total * quantity / line.quantity)\n"
_APPEND = '''        self._refunds.append(refund)
        return refund
'''
_COMPLETE = '''        self._refunds.append(refund)
        complete = all(self.refunded_quantity(order_id, l.sku) >= l.quantity for l in invoice.lines)
'''

VARIANTS = [
    {
        "name": "alt-cumulative-formula",
        "kind": "alternative",
        "intent": "Recompute both cumulative base amounts; a new OrderService method moves the state.",
        "edits": [
            ("orders.py", _TRANSITIONS, _NEW_TRANSITIONS),
            ("orders.py", "    def cancel(self, order_id: str) -> Order:", '''    def record_refund(self, order_id: str, complete: bool) -> Order:
        order = self.get(order_id)
        self._move(order, "refunded" if complete else "partially_refunded")
        return order

    def cancel(self, order_id: str) -> Order:'''),
            ("refunds.py", _STATUS, '''        if order.status not in ("shipped", "partially_refunded"):'''),
            ("refunds.py", _AMOUNT, '''        before = self.refunded_quantity(order_id, sku)
        after = before + quantity
        amount = (round_money(line.total * after / line.quantity)
                  - round_money(line.total * before / line.quantity))
'''),
            ("refunds.py", _APPEND, _COMPLETE + '''        self.orders.record_refund(order_id, complete)
        return refund
'''),
        ],
    },
    {
        "name": "alt-stored-amounts",
        "kind": "alternative",
        "intent": "Subtract what was already refunded for the line; state change through a generic transition method.",
        "edits": [
            ("orders.py", _TRANSITIONS, _NEW_TRANSITIONS),
            ("orders.py", "    def _require(self, order: Order, *statuses: str) -> None:", '''    def transition(self, order_id: str, status: str) -> Order:
        order = self.get(order_id)
        self._move(order, status)
        return order

    def _require(self, order: Order, *statuses: str) -> None:'''),
            ("refunds.py", _STATUS, '''        if order.status in ("refunded",) or order.status not in ("shipped", "partially_refunded"):'''),
            ("refunds.py", _AMOUNT, '''        target = round_money(line.total * (self.refunded_quantity(order_id, sku) + quantity) / line.quantity)
        amount = target - self.refunded_amount(order_id, sku)
'''),
            ("refunds.py", _APPEND, '''        self._refunds.append(refund)
        bought = sum(l.quantity for l in invoice.lines)
        returned = sum(r.quantity for r in self.refunds_for(order_id))
        self.orders.transition(order_id, "refunded" if returned == bought else "partially_refunded")
        return refund
'''),
        ],
    },
    {
        "name": "partial-last-unit-remainder",
        "kind": "partial",
        "intent": "Per-refund rounding with the final refund of a line taking the rest. Violates: each refund is the difference of the two cumulative base amounts.",
        "edits": [
            ("orders.py", _TRANSITIONS, _NEW_TRANSITIONS),
            ("orders.py", "    def cancel(self, order_id: str) -> Order:", '''    def record_refund(self, order_id: str, complete: bool) -> Order:
        order = self.get(order_id)
        self._move(order, "refunded" if complete else "partially_refunded")
        return order

    def cancel(self, order_id: str) -> Order:'''),
            ("refunds.py", _STATUS, '''        if order.status not in ("shipped", "partially_refunded"):'''),
            ("refunds.py", _AMOUNT, '''        if self.refunded_quantity(order_id, sku) + quantity == line.quantity:
            amount = line.total - self.refunded_amount(order_id, sku)
        else:
            amount = round_money(line.total * quantity / line.quantity)
'''),
            ("refunds.py", _APPEND, _COMPLETE + '''        self.orders.record_refund(order_id, complete)
        return refund
'''),
        ],
    },
    {
        "name": "partial-status-only",
        "kind": "partial",
        "intent": "Adds the refund states but keeps per-refund rounding. Violates: refunds of a line add up to its total.",
        "edits": [
            ("orders.py", _TRANSITIONS, _NEW_TRANSITIONS),
            ("orders.py", "    def cancel(self, order_id: str) -> Order:", '''    def record_refund(self, order_id: str, complete: bool) -> Order:
        order = self.get(order_id)
        self._move(order, "refunded" if complete else "partially_refunded")
        return order

    def cancel(self, order_id: str) -> Order:'''),
            ("refunds.py", _STATUS, '''        if order.status not in ("shipped", "partially_refunded"):'''),
            ("refunds.py", _APPEND, _COMPLETE + '''        self.orders.record_refund(order_id, complete)
        return refund
'''),
        ],
    },
    {
        "name": "partial-status-without-history",
        "kind": "partial",
        "intent": "Correct amounts, but sets Order.status directly. Violates: every refund adds a (state, time) entry to Order.history via the transition rules.",
        "edits": [
            ("refunds.py", _STATUS, '''        if order.status not in ("shipped", "partially_refunded"):'''),
            ("refunds.py", _AMOUNT, '''        before = self.refunded_quantity(order_id, sku)
        amount = (round_money(line.total * (before + quantity) / line.quantity)
                  - round_money(line.total * before / line.quantity))
'''),
            ("refunds.py", _APPEND, _COMPLETE + '''        order.status = "refunded" if complete else "partially_refunded"
        return refund
'''),
            ("orders.py", "Refunds (see ``refunds``) do not change the order state.",
             "Refunds (see ``refunds``) set ``partially_refunded`` / ``refunded``."),
        ],
    },
]
