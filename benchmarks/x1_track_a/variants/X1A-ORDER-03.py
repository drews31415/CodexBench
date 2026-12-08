"""X1A-ORDER-03 variants, written from the public task package (task.json, base, public checks)."""

_RECORD = '''        coupon = self.get(code)
        if order_id in self._uses:
            raise InvalidCoupon(f"order {order_id} already used a coupon")
        self._uses[order_id] = (coupon.code, customer_id)
'''
_PLACE = '''        if order.coupon_code is not None:
            self.coupons.validate(order.coupon_code, order.customer_id, self.subtotal(order), self.clock.now())
        self.inventory.reserve(order.order_id, dict(order.lines))
        self._move(order, "placed")
'''
_PAY = '''        if order.coupon_code is not None:
            self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)
        self._move(order, "paid")
'''

VARIANTS = [
    {
        "name": "alt-record-after-reserve",
        "kind": "alternative",
        "intent": "Shared limit check in the coupon book; place reserves stock, then records the use and undoes the reservation if that fails.",
        "edits": [
            ("coupons.py", '''        if coupon.max_uses is not None and self.uses(coupon.code) >= coupon.max_uses:
            raise InvalidCoupon(f"{coupon.code} is used up")
        if (coupon.max_uses_per_customer is not None
                and self.uses_by(coupon.code, customer_id) >= coupon.max_uses_per_customer):
            raise InvalidCoupon(f"{coupon.code} already used by this customer")
        return coupon
''', '''        self._check_limits(coupon, customer_id)
        return coupon

    def _check_limits(self, coupon: Coupon, customer_id: str) -> None:
        if coupon.max_uses is not None and self.uses(coupon.code) >= coupon.max_uses:
            raise InvalidCoupon(f"{coupon.code} is used up")
        if (coupon.max_uses_per_customer is not None
                and self.uses_by(coupon.code, customer_id) >= coupon.max_uses_per_customer):
            raise InvalidCoupon(f"{coupon.code} already used by this customer")
'''),
            ("coupons.py", _RECORD, '''        coupon = self.get(code)
        if order_id in self._uses:
            raise InvalidCoupon(f"order {order_id} already used a coupon")
        self._check_limits(coupon, customer_id)
        self._uses[order_id] = (coupon.code, customer_id)
'''),
            ("orders.py", _PLACE, '''        if order.coupon_code is not None:
            self.coupons.validate(order.coupon_code, order.customer_id, self.subtotal(order), self.clock.now())
        self.inventory.reserve(order.order_id, dict(order.lines))
        if order.coupon_code is not None:
            try:
                self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)
            except Exception:
                self.inventory.release(order.order_id)
                raise
        self._move(order, "placed")
'''),
            ("orders.py", _PAY, '''        self._move(order, "paid")
'''),
        ],
    },
    {
        "name": "alt-record-before-reserve",
        "kind": "alternative",
        "intent": "record_use counts inline; place records first and gives the use back when stock is short; pay only records when missing.",
        "edits": [
            ("coupons.py", _RECORD, '''        coupon = self.get(code)
        if order_id in self._uses:
            raise InvalidCoupon(f"order {order_id} already used a coupon")
        holders = [who for used, who in self._uses.values() if used == coupon.code]
        if coupon.max_uses is not None and len(holders) + 1 > coupon.max_uses:
            raise InvalidCoupon(f"{coupon.code} is used up")
        if coupon.max_uses_per_customer is not None and holders.count(customer_id) + 1 > coupon.max_uses_per_customer:
            raise InvalidCoupon(f"{coupon.code} already used by this customer")
        self._uses[order_id] = (coupon.code, customer_id)
'''),
            ("orders.py", _PLACE, '''        if order.coupon_code is not None:
            self.coupons.validate(order.coupon_code, order.customer_id, self.subtotal(order), self.clock.now())
            self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)
        try:
            self.inventory.reserve(order.order_id, dict(order.lines))
        except Exception:
            self.coupons.release_use(order.order_id)
            raise
        self._move(order, "placed")
'''),
            ("orders.py", _PAY, '''        if order.coupon_code is not None and not self.coupons.has_use(order.order_id):
            self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)
        self._move(order, "paid")
'''),
        ],
    },
    {
        "name": "partial-orders-only",
        "kind": "partial",
        "intent": "Moves recording to place but leaves record_use unchecked. Violates: record_use itself refuses to exceed the limits.",
        "edits": [
            ("orders.py", _PLACE, '''        if order.coupon_code is not None:
            self.coupons.validate(order.coupon_code, order.customer_id, self.subtotal(order), self.clock.now())
        self.inventory.reserve(order.order_id, dict(order.lines))
        if order.coupon_code is not None:
            self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)
        self._move(order, "placed")
'''),
            ("orders.py", _PAY, '''        self._move(order, "paid")
'''),
            ("coupons.py", "    def release_use(self, order_id: str) -> bool:", '''    def release_use(self, order_id: str) -> bool:  # also used by cancel of placed orders'''),
        ],
    },
    {
        "name": "partial-pay-still-records",
        "kind": "partial",
        "intent": "Records at place but forgets to drop the record in pay. Violates: pay records nothing new.",
        "edits": [
            ("coupons.py", _RECORD, '''        coupon = self.get(code)
        if order_id in self._uses:
            raise InvalidCoupon(f"order {order_id} already used a coupon")
        if coupon.max_uses is not None and self.uses(coupon.code) >= coupon.max_uses:
            raise InvalidCoupon(f"{coupon.code} is used up")
        if (coupon.max_uses_per_customer is not None
                and self.uses_by(coupon.code, customer_id) >= coupon.max_uses_per_customer):
            raise InvalidCoupon(f"{coupon.code} already used by this customer")
        self._uses[order_id] = (coupon.code, customer_id)
'''),
            ("orders.py", _PLACE, '''        if order.coupon_code is not None:
            self.coupons.validate(order.coupon_code, order.customer_id, self.subtotal(order), self.clock.now())
        self.inventory.reserve(order.order_id, dict(order.lines))
        if order.coupon_code is not None:
            self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)
        self._move(order, "placed")
'''),
        ],
    },
    {
        "name": "partial-use-leaks-on-out-of-stock",
        "kind": "partial",
        "intent": "Records the use before reserving stock and never gives it back. Violates: when the stock reservation fails no coupon use is left behind.",
        "edits": [
            ("coupons.py", _RECORD, '''        coupon = self.get(code)
        if order_id in self._uses:
            raise InvalidCoupon(f"order {order_id} already used a coupon")
        if coupon.max_uses is not None and self.uses(coupon.code) >= coupon.max_uses:
            raise InvalidCoupon(f"{coupon.code} is used up")
        if (coupon.max_uses_per_customer is not None
                and self.uses_by(coupon.code, customer_id) >= coupon.max_uses_per_customer):
            raise InvalidCoupon(f"{coupon.code} already used by this customer")
        self._uses[order_id] = (coupon.code, customer_id)
'''),
            ("orders.py", _PLACE, '''        if order.coupon_code is not None:
            self.coupons.validate(order.coupon_code, order.customer_id, self.subtotal(order), self.clock.now())
            self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)
        self.inventory.reserve(order.order_id, dict(order.lines))
        self._move(order, "placed")
'''),
            ("orders.py", _PAY, '''        self._move(order, "paid")
'''),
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
        "name": 'alt-independent-record-then-reserve',
        "kind": 'alternative',
        "intent": 'Independent (public-only session): place validates the coupon, records its use and then reserves stock, withdrawing the use again on OutOfStock; pay records nothing; record_use refuses a duplicate order id and, through a _limit_error helper shared with validate, any use over max_uses or max_uses_per_customer.',
        "edits": [
            ('coupons.py',
             'and ``uses_by`` count the recorded uses.\n',
             'and ``uses_by`` count the recorded uses. ``record_use`` keeps the use limits itself: a use\nthat would go over ``max_uses`` or ``max_uses_per_customer`` is refused and not recorded.\n'),
            ('coupons.py',
             '\n    def validate(self, code: str, customer_id: str, subtotal, now: int) -> Coupon:\n',
             '\n    def _limit_error(self, coupon: Coupon, customer_id: str) -> str | None:\n        """Why one more use of ``coupon`` by ``customer_id`` is not allowed, or None."""\n        if coupon.max_uses is not None and self.uses(coupon.code) >= coupon.max_uses:\n            return f"{coupon.code} is used up"\n        if (coupon.max_uses_per_customer is not None\n                and self.uses_by(coupon.code, customer_id) >= coupon.max_uses_per_customer):\n            return f"{coupon.code} already used by this customer"\n        return None\n\n    def validate(self, code: str, customer_id: str, subtotal, now: int) -> Coupon:\n'),
            ('coupons.py',
             '        if coupon.max_uses is not None and self.uses(coupon.code) >= coupon.max_uses:\n            raise InvalidCoupon(f"{coupon.code} is used up")\n        if (coupon.max_uses_per_customer is not None\n                and self.uses_by(coupon.code, customer_id) >= coupon.max_uses_per_customer):\n            raise InvalidCoupon(f"{coupon.code} already used by this customer")\n',
             '        problem = self._limit_error(coupon, customer_id)\n        if problem is not None:\n            raise InvalidCoupon(problem)\n'),
            ('coupons.py',
             '            raise InvalidCoupon(f"order {order_id} already used a coupon")\n        self._uses[order_id] = (coupon.code, customer_id)\n',
             '            raise InvalidCoupon(f"order {order_id} already used a coupon")\n        problem = self._limit_error(coupon, customer_id)\n        if problem is not None:\n            raise InvalidCoupon(problem)\n        self._uses[order_id] = (coupon.code, customer_id)\n'),
            ('orders.py',
             '* ``place`` checks the coupon against the merchandise subtotal and reserves stock for every\n  line (all or nothing).\n* ``pay`` records the coupon use. ``ship`` takes the reserved units out of stock.\n',
             '* ``place`` checks the coupon against the merchandise subtotal, records the coupon use (so\n  placed, unpaid orders count toward the coupon limits) and reserves stock for every line\n  (all or nothing). When the stock is short the use is withdrawn again.\n* ``pay`` records nothing new. ``ship`` takes the reserved units out of stock.\n'),
            ('orders.py',
             'from order_errors import InvalidTransition, UnknownOrder\n',
             'from order_errors import InvalidTransition, OutOfStock, UnknownOrder\n'),
            ('orders.py',
             '            raise InvalidTransition(f"{order_id} has no lines")\n        if order.coupon_code is not None:\n',
             '            raise InvalidTransition(f"{order_id} has no lines")\n        holds_use = False\n        if order.coupon_code is not None:\n'),
            ('orders.py',
             '        self.inventory.reserve(order.order_id, dict(order.lines))\n',
             '            self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)\n            holds_use = True\n        try:\n            self.inventory.reserve(order.order_id, dict(order.lines))\n        except OutOfStock:\n            if holds_use:\n                self.coupons.release_use(order.order_id)\n            raise\n'),
            ('orders.py',
             '        if order.coupon_code is not None:\n            self.coupons.record_use(order.coupon_code, order.customer_id, order.order_id)\n',
             ''),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
