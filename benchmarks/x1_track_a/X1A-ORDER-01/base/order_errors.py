"""Exception types shared by the order modules."""


class OrderError(Exception):
    """Base class for every error raised by this package."""


class UnknownSku(OrderError):
    """The catalog has no product with this SKU."""


class OutOfStock(OrderError):
    """Not enough available units to reserve."""


class InvalidCoupon(OrderError):
    """The coupon is unknown, expired, below its minimum or used up."""


class InvalidTransition(OrderError):
    """The order is not in a state that allows the requested operation."""


class UnknownOrder(OrderError):
    """No order has this id."""


class UnknownRegion(OrderError):
    """The tax table has no such region or tax class."""


class RefundError(OrderError):
    """The refund is not allowed (wrong state, too many units, more than was paid)."""
