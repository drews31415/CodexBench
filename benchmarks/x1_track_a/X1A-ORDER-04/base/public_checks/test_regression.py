import unittest
from decimal import Decimal as D

from invoices import tax_breakdown
from shop import Shop
from tax import line_tax


class ExclusiveRegionsUnchanged(unittest.TestCase):
    def setUp(self):
        self.shop = Shop()
        self.shop.stock("book", "Book", "12.00", 5, tax_class="reduced", weight_grams=400)
        self.shop.stock("lamp", "Lamp", "30.00", 5, weight_grams=600)

    def test_exclusive_region(self):
        invoice = self.shop.quote("c1", "DE", {"book": 1, "lamp": 1})
        self.assertEqual([l.tax for l in invoice.lines], [D("0.84"), D("5.70")])
        self.assertEqual([l.total for l in invoice.lines], [D("12.84"), D("35.70")])
        self.assertEqual(invoice.shipping_tax, D("1.31"))
        self.assertEqual(invoice.grand_total, D("42.00") + D("6.54") + D("6.90") + D("1.31"))
        self.assertEqual(tax_breakdown(invoice), {"0.07": D("0.84"), "0.19": D("5.70")})

    def test_zero_tax_region_and_line_tax(self):
        invoice = self.shop.quote("c1", "US-OR", {"lamp": 2})
        self.assertEqual(invoice.tax_total, D("0.00"))
        self.assertEqual(invoice.grand_total, D("60.00") + D("6.90"))
        self.assertEqual(line_tax("10.00", "0.19"), D("1.90"))
        self.assertEqual(line_tax("0.05", "0.10"), D("0.01"))

    def test_free_shipping_threshold(self):
        invoice = self.shop.quote("c1", "DE", {"lamp": 4})
        self.assertEqual(invoice.shipping, D("0.00"))
        self.assertEqual(invoice.shipping_tax, D("0.00"))
        self.assertEqual(invoice.grand_total, D("142.80"))


if __name__ == "__main__":
    unittest.main()
