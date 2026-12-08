import unittest
from decimal import Decimal as D

from money import allocate
from shop import Shop


class ExactAllocation(unittest.TestCase):
    def test_largest_remainder(self):
        self.assertEqual(allocate("10.00", [1, 1, 1]), [D("3.34"), D("3.33"), D("3.33")])
        self.assertEqual(allocate("0.05", [1, 1, 1, 1]), [D("0.02"), D("0.01"), D("0.01"), D("0.01")])
        self.assertEqual(allocate("0.10", ["2.50", "2.50", "5.00"]), [D("0.03"), D("0.02"), D("0.05")])
        self.assertEqual(allocate("1.00", [3, 0, 7]), [D("0.30"), D("0.00"), D("0.70")])

    def test_invoice_taxes_the_discounted_amount(self):
        shop = Shop()
        for sku in ("a", "b", "c"):
            shop.stock(sku, sku.upper(), "10.00", 5)
        shop.coupons.add("TEN", "fixed", "10.00")
        order, invoice = shop.checkout("c1", "DE", {"a": 1, "b": 1, "c": 1}, "TEN")
        self.assertEqual([l.order_discount for l in invoice.lines], [D("3.34"), D("3.33"), D("3.33")])
        self.assertEqual([l.taxable for l in invoice.lines], [D("6.66"), D("6.67"), D("6.67")])
        self.assertEqual([l.tax for l in invoice.lines], [D("1.27"), D("1.27"), D("1.27")])
        self.assertEqual(invoice.order_discount_total, D("10.00"))
        self.assertEqual(invoice.tax_total, D("3.81"))
        self.assertEqual(invoice.grand_total, D("23.81"))
        self.assertEqual(shop.ledger.charged(order.order_id), D("23.81"))

    def test_percent_coupon_with_shipping(self):
        shop = Shop()
        shop.stock("tea", "Tea", "3.33", 10, weight_grams=100)
        shop.stock("mug", "Mug", "12.50", 5, weight_grams=400)
        shop.coupons.add("TWENTY", "percent", "20")
        invoice = shop.quote("c1", "DE", {"tea": 3, "mug": 1}, "TWENTY")
        self.assertEqual(invoice.order_discount_total, D("4.50"))
        self.assertEqual([l.order_discount for l in invoice.lines], [D("2.00"), D("2.50")])
        self.assertEqual([l.tax for l in invoice.lines], [D("1.52"), D("1.90")])
        self.assertEqual(invoice.shipping, D("6.90"))
        self.assertEqual(invoice.grand_total, D("17.99") + D("3.42") + D("6.90") + D("1.31"))


if __name__ == "__main__":
    unittest.main()
