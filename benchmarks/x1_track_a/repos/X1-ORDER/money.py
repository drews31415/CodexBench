"""Money helpers shared by pricing, invoices, shipping, payments and refunds.

Amounts are ``decimal.Decimal``. Floats are rejected so that no binary rounding sneaks in.
Rounding to cents is always ``ROUND_HALF_UP``.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def to_decimal(value) -> Decimal:
    """Convert ``str``, ``int`` or ``Decimal`` to a finite Decimal."""
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError("use str, int or Decimal for money, not float or bool")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, str):
        try:
            result = Decimal(value.strip())
        except InvalidOperation:
            raise ValueError(f"not a number: {value!r}") from None
    else:
        raise TypeError(f"unsupported money value: {type(value).__name__}")
    if not result.is_finite():
        raise ValueError("money must be finite")
    return result


def round_money(value) -> Decimal:
    """Round to cents, half up."""
    return to_decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def money_sum(values) -> Decimal:
    """Exact sum of the values, rounded to cents once at the end."""
    total = Decimal(0)
    for value in values:
        total += to_decimal(value)
    return round_money(total)


def percent_of(amount, percent) -> Decimal:
    """``percent`` percent of ``amount``, rounded to cents."""
    return round_money(to_decimal(amount) * to_decimal(percent) / 100)


def split_evenly(amount, parts: int) -> list[Decimal]:
    """Split into ``parts`` cent amounts that differ by at most one cent; earlier parts get the extra."""
    if not isinstance(parts, int) or parts <= 0:
        raise ValueError("parts must be a positive integer")
    cents = int(round_money(amount) / CENT)
    sign = -1 if cents < 0 else 1
    base, extra = divmod(abs(cents), parts)
    return [sign * (base + (1 if index < extra else 0)) * CENT for index in range(parts)]


def allocate(amount, weights) -> list[Decimal]:
    """Split ``amount`` in proportion to ``weights``; one rounded share per weight, in order.

    Weights must be non-negative and at least one must be positive. An empty weight list
    gives an empty result.
    """
    weights = [to_decimal(w) for w in weights]
    if not weights:
        return []
    if any(w < 0 for w in weights):
        raise ValueError("weights must be non-negative")
    total = sum(weights)
    if total == 0:
        raise ValueError("at least one weight must be positive")
    amount = round_money(amount)
    return [round_money(amount * w / total) for w in weights]


def format_money(value, currency: str = "EUR") -> str:
    return f"{round_money(value):.2f} {currency}"
