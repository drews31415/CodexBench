import unittest
from decimal import Decimal as D

from shop import Shop


class TaxInclusiveRegion(unittest.TestCase):
    def test_included_tax_helper(self):
        import tax
        self.assertEqual(tax.included_tax("19.99", "0.19"), D("3.19"))
        self.assertEqual(tax.included_tax(D("12.00"), D("0.10")), D("1.09"))
        self.assertEqual(tax.included_tax("6.90", "0"), D("0.00"))

    def test_lines_and_shipping_are_gross(self):
        shop = Shop()
        shop.stock("book", "Book", "12.00", 5, tax_class="reduced", weight_grams=400)
        shop.stock("lamp", "Lamp", "30.00", 5, weight_grams=600)
        order, invoice = shop.checkout("c1", "AT", {"book": 1, "lamp": 1})
        self.assertEqual([l.tax for l in invoice.lines], [D("1.09"), D("5.00")])
        self.assertEqual([l.total for l in invoice.lines], [D("12.00"), D("30.00")])
        self.assertEqual(invoice.shipping, D("6.90"))
        self.assertEqual(invoice.shipping_tax, D("1.15"))
        self.assertEqual(invoice.tax_total, D("7.24"))
        self.assertEqual(invoice.grand_total, D("48.90"))
        self.assertEqual(shop.ledger.charged(order.order_id), D("48.90"))

    def test_coupon_in_inclusive_region(self):
        shop = Shop()
        shop.stock("coat", "Coat", "50.00", 5)
        shop.coupons.add("TEN", "fixed", "10.00")
        invoice = shop.quote("c1", "AT", {"coat": 1}, "TEN")
        line = invoice.lines[0]
        self.assertEqual((line.taxable, line.tax, line.total), (D("40.00"), D("6.67"), D("40.00")))
        self.assertEqual(invoice.grand_total, D("40.00"))


if __name__ == "__main__":
    unittest.main()
