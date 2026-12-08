"""X1A-ORDER-04 variants, written from the public task package (task.json, base, public checks)."""

_LINE_TAX = '''def line_tax(net, rate) -> Decimal:
    """Tax on a net (tax-exclusive) amount, rounded to cents."""
    return round_money(to_decimal(net) * to_decimal(rate))
'''
_INCLUDED = _LINE_TAX + '''

def included_tax(gross, rate) -> Decimal:
    """Tax contained in a gross (tax-inclusive) amount."""
    gross = to_decimal(gross)
    return gross - round_money(gross / (1 + to_decimal(rate)))
'''
_LOOP_TAX = '''        taxable = line.net - share
        tax = line_tax(line.net, rate)
        lines.append(InvoiceLine(line.sku, line.quantity, line.unit_price, line.gross, line.promo_discount,
                                 line.net, share, taxable, rate, tax, taxable + tax))
    shipping = shipping_table.cost(order_weight(catalog, order.lines), subtotal - discount)
    shipping_tax = line_tax(shipping, tax_table.shipping_rate(order.region))
    tax_total = sum((line.tax for line in lines), ZERO) + shipping_tax
    grand_total = subtotal - discount + tax_total + shipping
'''

VARIANTS = [
    {
        "name": "alt-branch-in-invoice",
        "kind": "alternative",
        "intent": "included_tax helper; build_invoice branches on the region flag for lines, shipping and totals.",
        "edits": [
            ("tax.py", _LINE_TAX, _INCLUDED),
            ("invoices.py", "from tax import line_tax\n", "from tax import included_tax, line_tax\n"),
            ("invoices.py", _LOOP_TAX, '''        taxable = line.net - share
        inclusive = tax_table.region(order.region).prices_include_tax
        tax = included_tax(taxable, rate) if inclusive else line_tax(line.net, rate)
        total = taxable if inclusive else taxable + tax
        lines.append(InvoiceLine(line.sku, line.quantity, line.unit_price, line.gross, line.promo_discount,
                                 line.net, share, taxable, rate, tax, total))
    inclusive = tax_table.region(order.region).prices_include_tax
    shipping = shipping_table.cost(order_weight(catalog, order.lines), subtotal - discount)
    shipping_rate = tax_table.shipping_rate(order.region)
    shipping_tax = included_tax(shipping, shipping_rate) if inclusive else line_tax(shipping, shipping_rate)
    tax_total = sum((line.tax for line in lines), ZERO) + shipping_tax
    if inclusive:
        grand_total = sum((line.total for line in lines), ZERO) + shipping
    else:
        grand_total = subtotal - discount + tax_total + shipping
'''),
        ],
    },
    {
        "name": "alt-region-tax-function",
        "kind": "alternative",
        "intent": "The tax table hands out (tax, total) per amount for a region; the invoice uses it for lines and shipping.",
        "edits": [
            ("tax.py", "    def regions(self) -> list[str]:", '''    def tax_and_total(self, code: str, amount, rate):
        """``(tax, total)`` for an amount priced the way the region prices things."""
        amount = to_decimal(amount)
        if self.region(code).prices_include_tax:
            return included_tax(amount, rate), amount
        tax = line_tax(amount, rate)
        return tax, amount + tax

    def regions(self) -> list[str]:'''),
            ("tax.py", _LINE_TAX, _LINE_TAX + '''

def included_tax(gross, rate) -> Decimal:
    net = round_money(to_decimal(gross) / (Decimal(1) + to_decimal(rate)))
    return to_decimal(gross) - net
'''),
            ("invoices.py", _LOOP_TAX, '''        taxable = line.net - share
        if tax_table.region(order.region).prices_include_tax:
            tax, total = tax_table.tax_and_total(order.region, taxable, rate)
        else:
            tax = line_tax(line.net, rate)
            total = taxable + tax
        lines.append(InvoiceLine(line.sku, line.quantity, line.unit_price, line.gross, line.promo_discount,
                                 line.net, share, taxable, rate, tax, total))
    shipping = shipping_table.cost(order_weight(catalog, order.lines), subtotal - discount)
    shipping_tax, shipping_total = tax_table.tax_and_total(order.region, shipping, tax_table.shipping_rate(order.region))
    tax_total = sum((line.tax for line in lines), ZERO) + shipping_tax
    if tax_table.region(order.region).prices_include_tax:
        grand_total = sum((line.total for line in lines), ZERO) + shipping_total
    else:
        grand_total = subtotal - discount + tax_total + shipping
'''),
        ],
    },
    {
        "name": "partial-lines-only",
        "kind": "partial",
        "intent": "Gross lines but shipping still taxed on top. Violates: shipping is a gross amount in these regions.",
        "edits": [
            ("tax.py", _LINE_TAX, _INCLUDED),
            ("invoices.py", "from tax import line_tax\n", "from tax import included_tax, line_tax\n"),
            ("invoices.py", _LOOP_TAX, '''        taxable = line.net - share
        inclusive = tax_table.region(order.region).prices_include_tax
        tax = included_tax(taxable, rate) if inclusive else line_tax(line.net, rate)
        total = taxable if inclusive else taxable + tax
        lines.append(InvoiceLine(line.sku, line.quantity, line.unit_price, line.gross, line.promo_discount,
                                 line.net, share, taxable, rate, tax, total))
    shipping = shipping_table.cost(order_weight(catalog, order.lines), subtotal - discount)
    shipping_tax = line_tax(shipping, tax_table.shipping_rate(order.region))
    tax_total = sum((line.tax for line in lines), ZERO) + shipping_tax
    grand_total = sum((line.total for line in lines), ZERO) + shipping + shipping_tax
'''),
        ],
    },
    {
        "name": "partial-shared-line-tax",
        "kind": "partial",
        "intent": "Makes the shared line_tax extract tax from gross amounts. Violates: tax.line_tax and exclusive regions stay as they are.",
        "edits": [
            ("tax.py", _LINE_TAX, '''def line_tax(net, rate) -> Decimal:
    """Tax contained in an amount (prices include tax)."""
    amount = to_decimal(net)
    return amount - round_money(amount / (1 + to_decimal(rate)))


def included_tax(gross, rate) -> Decimal:
    return line_tax(gross, rate)
'''),
            ("invoices.py", _LOOP_TAX, '''        taxable = line.net - share
        tax = line_tax(taxable, rate)
        lines.append(InvoiceLine(line.sku, line.quantity, line.unit_price, line.gross, line.promo_discount,
                                 line.net, share, taxable, rate, tax, taxable))
    shipping = shipping_table.cost(order_weight(catalog, order.lines), subtotal - discount)
    shipping_tax = line_tax(shipping, tax_table.shipping_rate(order.region))
    tax_total = sum((line.tax for line in lines), ZERO) + shipping_tax
    grand_total = sum((line.total for line in lines), ZERO) + shipping
'''),
        ],
    },
    {
        "name": "partial-proportional-formula",
        "kind": "partial",
        "intent": "Computes the included tax as round(gross * rate / (1 + rate)). Violates: included_tax is gross - round(gross / (1 + rate)); the two differ on half-cent cases.",
        "edits": [
            ("tax.py", _LINE_TAX, _LINE_TAX + '''

def included_tax(gross, rate) -> Decimal:
    rate = to_decimal(rate)
    return round_money(to_decimal(gross) * rate / (1 + rate))
'''),
            ("invoices.py", "from tax import line_tax\n", "from tax import included_tax, line_tax\n"),
            ("invoices.py", _LOOP_TAX, '''        taxable = line.net - share
        inclusive = tax_table.region(order.region).prices_include_tax
        tax = included_tax(taxable, rate) if inclusive else line_tax(line.net, rate)
        total = taxable if inclusive else taxable + tax
        lines.append(InvoiceLine(line.sku, line.quantity, line.unit_price, line.gross, line.promo_discount,
                                 line.net, share, taxable, rate, tax, total))
    inclusive = tax_table.region(order.region).prices_include_tax
    shipping = shipping_table.cost(order_weight(catalog, order.lines), subtotal - discount)
    shipping_rate = tax_table.shipping_rate(order.region)
    shipping_tax = included_tax(shipping, shipping_rate) if inclusive else line_tax(shipping, shipping_rate)
    tax_total = sum((line.tax for line in lines), ZERO) + shipping_tax
    grand_total = (sum((line.total for line in lines), ZERO) + shipping if inclusive
                   else subtotal - discount + tax_total + shipping)
'''),
        ],
    },
]
