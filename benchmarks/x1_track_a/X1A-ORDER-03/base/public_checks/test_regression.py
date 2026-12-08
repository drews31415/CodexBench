import unittest
from decimal import Decimal as D

from order_errors import InvalidCoupon
from shop import Shop


class ExistingBehaviour(unittest.TestCase):
    def setUp(self):
        self.shop = Shop()
        self.shop.stock("tea", "Tea", "5.00", 10)
        self.shop.coupons.add("ONCE", "fixed", "1.00", max_uses=1)

    def test_quote_records_nothing(self):
        for _ in range(3):
            invoice = self.shop.quote("c1", "DE", {"tea": 2}, "ONCE")
            self.assertEqual(invoice.order_discount_total, D("1.00"))
        self.assertEqual(self.shop.coupons.uses("ONCE"), 0)
        order, _ = self.shop.checkout("c1", "DE", {"tea": 2}, "ONCE")
        self.assertEqual(self.shop.coupons.uses("ONCE"), 1)
        self.assertTrue(self.shop.coupons.has_use(order.order_id))
        with self.assertRaises(InvalidCoupon):
            self.shop.quote("c2", "DE", {"tea": 1}, "ONCE")

    def test_expiry_and_minimum(self):
        self.shop.coupons.add("SOON", "fixed", "2.00", expires_at=self.shop.clock.now() + 60)
        self.shop.coupons.add("BIG", "fixed", "2.00", min_subtotal="50.00")
        late = self.shop.draft("c1", "DE", {"tea": 1}, "SOON")
        self.shop.clock.advance(60)
        with self.assertRaises(InvalidCoupon):
            self.shop.orders.place(late.order_id)
        small = self.shop.draft("c1", "DE", {"tea": 1}, "BIG")
        with self.assertRaises(InvalidCoupon):
            self.shop.orders.place(small.order_id)
        self.assertEqual(self.shop.inventory.reserved("tea"), 0)

    def test_discount_amounts_and_duplicate_record(self):
        coupons = self.shop.coupons
        coupons.add("HUGE", "fixed", "99.00")
        coupons.add("PCT", "percent", "12.5")
        self.assertEqual(coupons.discount_amount(coupons.get("HUGE"), "10.00"), D("10.00"))
        self.assertEqual(coupons.discount_amount(coupons.get("pct"), "10.00"), D("1.25"))
        coupons.record_use("HUGE", "c1", "o9")
        with self.assertRaises(InvalidCoupon):
            coupons.record_use("PCT", "c1", "o9")
        self.assertTrue(coupons.release_use("o9"))
        self.assertFalse(coupons.release_use("o9"))

    def test_cancel_releases_stock(self):
        order = self.shop.draft("c1", "DE", {"tea": 4})
        self.shop.orders.place(order.order_id)
        self.assertEqual(self.shop.inventory.available("tea"), 6)
        self.shop.orders.cancel(order.order_id)
        self.assertEqual(self.shop.inventory.available("tea"), 10)


if __name__ == "__main__":
    unittest.main()
