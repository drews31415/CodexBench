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


# --- Independent alternatives (and partial fixes) from a separate session ---
# Written by a session that saw only public material: task.json, the public base repo
# and its public checks. It did not open the other variants in this file, any kit,
# curator tests or results. Appended after the existing entries, so the reference
# (the first alternative) is unchanged.
_PUBLIC_ONLY_SESSION_VARIANTS = [
    {
        "name": 'alt-independent-record-refund',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): refund amounts are differences of a cumulative_basis(total, quantity, units) helper; shipped and partially_refunded orders are refundable, and OrderService.record_refund moves the order through TRANSITIONS (with a partially_refunded self-loop) to partially_refunded or refunded, one history entry per refund.',
        "edits": [
            ('orders.py',
             'Refunds (see ``refunds``) do not change the order state.\n',
             'Refunds (see ``refunds``) move a shipped order to ``partially_refunded`` (again on every\nfurther partial refund) and finally to ``refunded``, through ``record_refund``.\n'),
            ('orders.py',
             '    "shipped": set(),\n',
             '    "shipped": {"partially_refunded", "refunded"},\n    "partially_refunded": {"partially_refunded", "refunded"},\n    "refunded": set(),\n'),
            ('orders.py',
             '}\n\n',
             '}\nREFUNDABLE = ("shipped", "partially_refunded")\n\n'),
            ('orders.py',
             '\n    def cancel(self, order_id: str) -> Order:\n',
             '\n    def record_refund(self, order_id: str, complete: bool) -> Order:\n        """After a refund: ``refunded`` when every unit is refunded, else ``partially_refunded``.\n\n        Each call adds one history entry, also when the order stays partially refunded.\n        """\n        order = self.get(order_id)\n        self._require(order, *REFUNDABLE)\n        self._move(order, "refunded" if complete else "partially_refunded")\n        return order\n\n    def cancel(self, order_id: str) -> Order:\n'),
            ('refunds.py',
             '``refund_line`` refunds ``quantity`` units of one invoice line of a shipped order: the\nmoney goes back through the payment ledger and the units are restocked. A line can be\nrefunded in several steps, but never more units than were bought.\n',
             '``refund_line`` refunds ``quantity`` units of one invoice line of a shipped (or partially\nrefunded) order: the money goes back through the payment ledger and the units are\nrestocked. A line can be refunded in several steps, but never more units than were bought.\n\nAmounts are cumulative: after ``k`` of ``n`` units the line has paid back\n``round_money(total * k / n)`` in all, so the steps of a line always add up to its total.\n'),
            ('refunds.py',
             '    at: int\n\n',
             '    at: int\n\n\ndef cumulative_basis(total, quantity: int, units: int) -> Decimal:\n    """What refunding ``units`` of a line of ``quantity`` units worth ``total`` pays back in all."""\n    return round_money(total * units / quantity)\n\n'),
            ('refunds.py',
             '        if order.status != "shipped":\n',
             '        if order.status not in ("shipped", "partially_refunded"):\n'),
            ('refunds.py',
             '        if self.refunded_quantity(order_id, sku) + quantity > line.quantity:\n',
             '        before = self.refunded_quantity(order_id, sku)\n        if before + quantity > line.quantity:\n'),
            ('refunds.py',
             '        amount = round_money(line.total * quantity / line.quantity)\n        self.ledger.refund(order_id, amount)\n',
             '        amount = (cumulative_basis(line.total, line.quantity, before + quantity)\n                  - cumulative_basis(line.total, line.quantity, before))\n        if amount > 0:\n            self.ledger.refund(order_id, amount)\n'),
            ('refunds.py',
             '        self._refunds.append(refund)\n        return refund\n',
             '        self._refunds.append(refund)\n        complete = all(self.refunded_quantity(order_id, item.sku) >= item.quantity for item in invoice.lines)\n        self.orders.record_refund(order_id, complete)\n        return refund\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
