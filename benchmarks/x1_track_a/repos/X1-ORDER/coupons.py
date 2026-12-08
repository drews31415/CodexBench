"""Order-level coupons.

A coupon is either a fixed amount or a percentage of the merchandise subtotal (line nets
after promotions). The discount never exceeds that subtotal. Limits: optional expiry time,
minimum subtotal, total number of uses and uses per customer.

Uses are recorded per order with ``record_use`` and dropped with ``release_use``; ``uses``
and ``uses_by`` count the recorded uses.
"""

from dataclasses import dataclass
from decimal import Decimal

from money import ZERO, percent_of, round_money, to_decimal
from order_errors import InvalidCoupon


@dataclass(frozen=True)
class Coupon:
    code: str
    kind: str
    value: Decimal
    min_subtotal: Decimal = ZERO
    expires_at: int | None = None
    max_uses: int | None = None
    max_uses_per_customer: int | None = None


class CouponBook:
    def __init__(self):
        self._coupons: dict[str, Coupon] = {}
        self._uses: dict[str, tuple[str, str]] = {}  # order_id -> (code, customer_id)

    def add(self, code: str, kind: str, value, min_subtotal="0", expires_at: int | None = None,
            max_uses: int | None = None, max_uses_per_customer: int | None = None) -> Coupon:
        if kind not in {"fixed", "percent"}:
            raise ValueError("kind must be 'fixed' or 'percent'")
        if code in self._coupons:
            raise ValueError(f"duplicate coupon: {code}")
        coupon = Coupon(code.upper(), kind, to_decimal(value), round_money(min_subtotal), expires_at,
                        max_uses, max_uses_per_customer)
        self._coupons[coupon.code] = coupon
        return coupon

    def get(self, code: str) -> Coupon:
        try:
            return self._coupons[code.upper()]
        except (KeyError, AttributeError):
            raise InvalidCoupon(f"unknown coupon: {code}") from None

    def uses(self, code: str) -> int:
        code = self.get(code).code
        return sum(1 for used, _ in self._uses.values() if used == code)

    def uses_by(self, code: str, customer_id: str) -> int:
        code = self.get(code).code
        return sum(1 for used, who in self._uses.values() if used == code and who == customer_id)

    def validate(self, code: str, customer_id: str, subtotal, now: int) -> Coupon:
        """Return the coupon if it may be applied now; raise ``InvalidCoupon`` otherwise."""
        coupon = self.get(code)
        if coupon.expires_at is not None and now >= coupon.expires_at:
            raise InvalidCoupon(f"{coupon.code} expired")
        if to_decimal(subtotal) < coupon.min_subtotal:
            raise InvalidCoupon(f"{coupon.code} needs a subtotal of {coupon.min_subtotal}")
        if coupon.max_uses is not None and self.uses(coupon.code) >= coupon.max_uses:
            raise InvalidCoupon(f"{coupon.code} is used up")
        if (coupon.max_uses_per_customer is not None
                and self.uses_by(coupon.code, customer_id) >= coupon.max_uses_per_customer):
            raise InvalidCoupon(f"{coupon.code} already used by this customer")
        return coupon

    def discount_amount(self, coupon: Coupon, subtotal) -> Decimal:
        subtotal = round_money(subtotal)
        if subtotal <= 0:
            return ZERO
        if coupon.kind == "fixed":
            amount = round_money(coupon.value)
        else:
            amount = percent_of(subtotal, coupon.value)
        return min(amount, subtotal)

    def record_use(self, code: str, customer_id: str, order_id: str) -> None:
        coupon = self.get(code)
        if order_id in self._uses:
            raise InvalidCoupon(f"order {order_id} already used a coupon")
        self._uses[order_id] = (coupon.code, customer_id)

    def release_use(self, order_id: str) -> bool:
        return self._uses.pop(order_id, None) is not None

    def has_use(self, order_id: str) -> bool:
        return order_id in self._uses
