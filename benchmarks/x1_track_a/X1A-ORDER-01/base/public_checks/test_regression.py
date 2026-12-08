import unittest
from decimal import Decimal as D

from money import allocate, split_evenly
from payments import split_payment
from pricing import percent_off
from shipping import split_by_weight
from shop import Shop


class ExistingBehaviour(unittest.TestCase):
    def test_helpers_keep_their_contract(self):
        self.assertEqual(split_evenly("1.00", 3), [D("0.34"), D("0.33"), D("0.33")])
        self.assertEqual(allocate("1.00", [1, 3]), [D("0.25"), D("0.75")])
        self.assertEqual(allocate("5.00", []), [])
        with self.assertRaises(ValueError):
            allocate("1.00", [0, 0])
        with self.assertRaises(ValueError):
            allocate("1.00", [1, -1])
        self.assertEqual(split_payment("50.00", [1, 1]), [D("25.00"), D("25.00")])
        self.assertEqual(split_by_weight("9.00", [0, 100, 200]), [D("0.00"), D("3.00"), D("6.00")])
        self.assertEqual(split_by_weight("4.90", [0, 0]), [D("0.00"), D("0.00")])

    def test_invoice_without_coupon(self):
        shop = Shop()
        shop.stock("tea", "Tea", "3.33", 10, weight_grams=100)
        shop.stock("book", "Book", "20.00", 5, tax_class="reduced", weight_grams=700)
        invoice = shop.quote("c1", "DE", {"tea": 3, "book": 1})
        self.assertEqual([l.tax for l in invoice.lines], [D("1.90"), D("1.40")])
        self.assertEqual([l.order_discount for l in invoice.lines], [D("0.00"), D("0.00")])
        self.assertEqual(invoice.shipping, D("6.90"))
        self.assertEqual(invoice.shipping_tax, D("1.31"))
        self.assertEqual(invoice.grand_total, D("29.99") + D("3.30") + D("6.90") + D("1.31"))

    def test_promotions_and_free_shipping(self):
        shop = Shop(rules=[percent_off("mug", "10")])
        shop.stock("mug", "Mug", "25.00", 10, weight_grams=400)
        invoice = shop.quote("c1", "DE", {"mug": 4})
        line = invoice.lines[0]
        self.assertEqual((line.gross, line.promo_discount, line.net), (D("100.00"), D("10.00"), D("90.00")))
        self.assertEqual(invoice.shipping, D("6.90"))
        invoice = shop.quote("c1", "DE", {"mug": 5})
        self.assertEqual(invoice.shipping, D("0.00"))
        self.assertEqual(invoice.grand_total, D("112.50") + D("21.38"))

    def test_zero_tax_region(self):
        shop = Shop()
        shop.stock("pen", "Pen", "1.25", 10)
        shop.coupons.add("HALF", "percent", "50")
        invoice = shop.quote("c1", "US-OR", {"pen": 2}, "HALF")
        self.assertEqual(invoice.tax_total, D("0.00"))
        self.assertEqual(invoice.grand_total, D("1.25"))


if __name__ == "__main__":
    unittest.main()
