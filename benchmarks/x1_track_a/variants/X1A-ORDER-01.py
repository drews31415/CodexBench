"""X1A-ORDER-01 variants, written from the public task package (task.json, base, public checks)."""

_ALLOCATE_TAIL = '''    amount = round_money(amount)
    return [round_money(amount * w / total) for w in weights]
'''
_TAX_LINE = "        tax = line_tax(line.net, rate)\n"
_GRAND = "    grand_total = subtotal - discount + tax_total + shipping\n"

VARIANTS = [
    {
        "name": "alt-integer-cents",
        "kind": "alternative",
        "intent": "Largest remainder on integer cents with divmod; sign handled by recursion; invoice taxes taxable.",
        "edits": [
            ("money.py", _ALLOCATE_TAIL, '''    amount = round_money(amount)
    if amount < 0:
        return [-share for share in allocate(-amount, weights)]
    cents = int(amount / CENT)
    floors, remainders = [], []
    for index, weight in enumerate(weights):
        whole, rest = divmod(cents * weight, total)
        floors.append(int(whole))
        remainders.append((-(rest / total), index))
    for _, index in sorted(remainders)[: cents - sum(floors)]:
        floors[index] += 1
    return [Decimal(value) * CENT for value in floors]
'''),
            ("invoices.py", _TAX_LINE, "        tax = line_tax(taxable, rate)\n"),
            ("invoices.py", _GRAND, "    grand_total = sum((line.total for line in lines), ZERO) + shipping + shipping_tax\n"),
        ],
    },
    {
        "name": "alt-fraction-shares",
        "kind": "alternative",
        "intent": "Exact Fraction shares, floor, then hand out cents by (fraction desc, index asc); invoice sums line totals.",
        "edits": [
            ("money.py", "from decimal import ROUND_HALF_UP, Decimal, InvalidOperation\n",
             "import math\nfrom decimal import ROUND_HALF_UP, Decimal, InvalidOperation\nfrom fractions import Fraction\n"),
            ("money.py", _ALLOCATE_TAIL, '''    amount = round_money(amount)
    sign = -1 if amount < 0 else 1
    cents = abs(int(amount * 100))
    exact = [Fraction(cents) * Fraction(w) / Fraction(total) for w in weights]
    shares = [math.floor(x) for x in exact]
    left = cents - sum(shares)
    order = sorted(range(len(exact)), key=lambda i: (-(exact[i] - shares[i]), i))
    for i in order[:left]:
        shares[i] += 1
    return [(Decimal(sign * s) / 100).quantize(CENT) for s in shares]
'''),
            ("invoices.py", _TAX_LINE, "        tax = line_tax(taxable, rate)  # tax after the coupon share\n"),
            ("invoices.py", _GRAND, '''    grand_total = shipping + shipping_tax
    for line in lines:
        grand_total += line.total
'''),
        ],
    },
    {
        "name": "partial-allocate-only",
        "kind": "partial",
        "intent": "Fixes the allocation but still taxes the pre-coupon net. Violates: line tax is computed on taxable.",
        "edits": [
            ("money.py", _ALLOCATE_TAIL, '''    amount = round_money(amount)
    if amount < 0:
        return [-share for share in allocate(-amount, weights)]
    cents = int(amount / CENT)
    floors, remainders = [], []
    for index, weight in enumerate(weights):
        whole, rest = divmod(cents * weight, total)
        floors.append(int(whole))
        remainders.append((-(rest / total), index))
    for _, index in sorted(remainders)[: cents - sum(floors)]:
        floors[index] += 1
    return [Decimal(value) * CENT for value in floors]
'''),
            ("invoices.py", _GRAND, "    grand_total = sum((line.total for line in lines), ZERO) + shipping + shipping_tax\n"),
        ],
    },
    {
        "name": "partial-remainder-to-last",
        "kind": "partial",
        "intent": "Rounds each share and lets the last share absorb the difference. Violates: leftover cents go to the largest fractional parts, ties to the earlier item.",
        "edits": [
            ("money.py", _ALLOCATE_TAIL, '''    amount = round_money(amount)
    shares = [round_money(amount * w / total) for w in weights]
    last = max(i for i, w in enumerate(weights) if w > 0)
    shares[last] += amount - sum(shares)
    return shares
'''),
            ("invoices.py", _TAX_LINE, "        tax = line_tax(taxable, rate)\n"),
            ("invoices.py", _GRAND, "    grand_total = sum((line.total for line in lines), ZERO) + shipping + shipping_tax\n"),
        ],
    },
    {
        "name": "partial-signed-floor",
        "kind": "partial",
        "intent": "Largest remainder with floor on signed values. Violates: a negative amount gives the negated result of the positive amount.",
        "edits": [
            ("money.py", "from decimal import ROUND_HALF_UP, Decimal, InvalidOperation\n",
             "import math\nfrom decimal import ROUND_HALF_UP, Decimal, InvalidOperation\nfrom fractions import Fraction\n"),
            ("money.py", _ALLOCATE_TAIL, '''    amount = round_money(amount)
    cents = int(amount * 100)
    exact = [Fraction(cents) * Fraction(w) / Fraction(total) for w in weights]
    shares = [math.floor(x) for x in exact]
    order = sorted(range(len(exact)), key=lambda i: (-(exact[i] - shares[i]), i))
    for i in order[: cents - sum(shares)]:
        shares[i] += 1
    return [(Decimal(s) / 100).quantize(CENT) for s in shares]
'''),
            ("invoices.py", _TAX_LINE, "        tax = line_tax(taxable, rate)\n"),
            ("invoices.py", _GRAND, "    grand_total = sum((line.total for line in lines), ZERO) + shipping + shipping_tax\n"),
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
        "name": 'alt-independent-fraction-cents',
        "kind": 'alternative',
        "intent": "Independent (public-only session): allocate works in integer cents with exact fractions.Fraction shares (floor first, leftover cents to the largest fractional parts, earlier on ties, sign applied afterwards); build_invoice taxes each line's taxable amount and sums order_discount_total, tax_total and grand_total from the lines plus shipping and shipping tax.",
        "edits": [
            ('invoices.py',
             'All tax is computed tax-exclusive (on top of the amounts).\n',
             "All tax is computed tax-exclusive (on top of the amounts), on the taxable amount of each\nline, that is after the line's share of the coupon. The invoice totals are sums of the lines.\n"),
            ('invoices.py',
             '        tax = line_tax(line.net, rate)\n',
             '        tax = line_tax(taxable, rate)\n'),
            ('invoices.py',
             '    shipping_tax = line_tax(shipping, tax_table.shipping_rate(order.region))\n    tax_total = sum((line.tax for line in lines), ZERO) + shipping_tax\n',
             '    shipping_tax = line_tax(shipping, tax_table.shipping_rate(order.region))\n    discount_total = sum((line.order_discount for line in lines), ZERO)\n    tax_total = sum((line.tax for line in lines), ZERO) + shipping_tax\n'),
            ('invoices.py',
             '    grand_total = subtotal - discount + tax_total + shipping\n    return Invoice(order.order_id, order.region, order.coupon_code, tuple(lines), subtotal, discount, shipping,\n                   shipping_tax, tax_total, grand_total)\n',
             '    grand_total = sum((line.total for line in lines), ZERO) + shipping + shipping_tax\n    return Invoice(order.order_id, order.region, order.coupon_code, tuple(lines), subtotal, discount_total,\n                   shipping, shipping_tax, tax_total, grand_total)\n'),
            ('money.py',
             'from decimal import ROUND_HALF_UP, Decimal, InvalidOperation\n\n',
             'from decimal import ROUND_HALF_UP, Decimal, InvalidOperation\nfrom fractions import Fraction\n\n'),
            ('money.py',
             '    """Split ``amount`` in proportion to ``weights``; one rounded share per weight, in order.\n',
             '    """Split ``amount`` in proportion to ``weights``; one cent share per weight, in order.\n'),
            ('money.py',
             '    Weights must be non-negative and at least one must be positive. An empty weight list\n    gives an empty result.\n',
             '    The shares always add up to ``round_money(amount)``: every weight first gets the floor of\n    its exact share (in cents, computed with fractions, so nothing is rounded early), then the\n    cents left over go one each to the largest fractional parts, earlier entries first on\n    ties. A negative amount gives the negated split of its absolute value. Weights must be\n    non-negative and at least one must be positive. An empty weight list gives an empty result.\n'),
            ('money.py',
             '    amount = round_money(amount)\n    return [round_money(amount * w / total) for w in weights]\n',
             '    cents = int(round_money(amount) / CENT)\n    sign, cents = (-1 if cents < 0 else 1), abs(cents)\n    exact = [Fraction(cents) * Fraction(w) / Fraction(total) for w in weights]\n    shares = [int(share) for share in exact]  # floor: every share is non-negative\n    leftover = cents - sum(shares)\n    by_remainder = sorted(range(len(exact)), key=lambda index: (-(exact[index] - shares[index]), index))\n    for index in by_remainder[:leftover]:\n        shares[index] += 1\n    return [Decimal(sign * share) * CENT for share in shares]\n'),
        ],
    },
]
VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]
