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
