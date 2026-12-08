import unittest

from order_errors import InvalidCoupon
from shop import Shop


def make():
    shop = Shop()
    shop.stock("tea", "Tea", "5.00", 10)
    shop.coupons.add("ONCE", "fixed", "1.00", max_uses=1)
    shop.coupons.add("MINE", "percent", "10", max_uses_per_customer=1)
    return shop


class UseReservedAtPlace(unittest.TestCase):
    def test_unpaid_order_holds_the_only_use(self):
        shop = make()
        first = shop.draft("c1", "DE", {"tea": 1}, "ONCE")
        shop.orders.place(first.order_id)
        self.assertEqual(shop.coupons.uses("ONCE"), 1)
        second = shop.draft("c2", "DE", {"tea": 1}, "ONCE")
        with self.assertRaises(InvalidCoupon):
            shop.orders.place(second.order_id)
        self.assertEqual(shop.orders.get(second.order_id).status, "draft")
        self.assertEqual(shop.inventory.reservation(second.order_id), {})
        shop.orders.cancel(first.order_id)
        self.assertEqual(shop.coupons.uses("ONCE"), 0)
        shop.orders.place(second.order_id)
        shop.pay(second.order_id)
        self.assertEqual(shop.coupons.uses("ONCE"), 1)
        self.assertTrue(shop.coupons.has_use(second.order_id))

    def test_per_customer_limit_counts_unpaid_orders(self):
        shop = make()
        a = shop.draft("c1", "DE", {"tea": 1}, "MINE")
        shop.orders.place(a.order_id)
        b = shop.draft("c1", "DE", {"tea": 2}, "MINE")
        with self.assertRaises(InvalidCoupon):
            shop.orders.place(b.order_id)
        c = shop.draft("c2", "DE", {"tea": 1}, "MINE")
        shop.orders.place(c.order_id)
        self.assertEqual(shop.coupons.uses_by("MINE", "c1"), 1)
        self.assertEqual(shop.coupons.uses("MINE"), 2)

    def test_record_use_enforces_the_limits(self):
        shop = make()
        shop.coupons.record_use("ONCE", "c1", "x1")
        with self.assertRaises(InvalidCoupon):
            shop.coupons.record_use("ONCE", "c2", "x2")
        self.assertFalse(shop.coupons.has_use("x2"))
        shop.coupons.record_use("MINE", "c3", "y1")
        with self.assertRaises(InvalidCoupon):
            shop.coupons.record_use("MINE", "c3", "y2")
        shop.coupons.record_use("MINE", "c4", "y3")
        self.assertEqual((shop.coupons.uses("ONCE"), shop.coupons.uses("MINE")), (1, 2))


if __name__ == "__main__":
    unittest.main()
