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
