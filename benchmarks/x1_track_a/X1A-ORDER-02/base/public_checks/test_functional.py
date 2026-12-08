import unittest
from decimal import Decimal as D

from shop import Shop


def shipped_order():
    shop = Shop()
    shop.stock("cup", "Cup", "0.99", 10)
    shop.stock("saucer", "Saucer", "2.00", 10)
    order, invoice = shop.checkout("c1", "DE", {"cup": 3, "saucer": 1})
    shop.ship(order.order_id)
    return shop, order.order_id, invoice


class CumulativeRefunds(unittest.TestCase):
    def test_unit_by_unit_refunds_add_up_to_the_line_total(self):
        shop, oid, invoice = shipped_order()
        self.assertEqual(invoice.line("cup").total, D("3.53"))
        amounts = [shop.refund(oid, "cup", 1).amount for _ in range(3)]
        self.assertEqual(amounts, [D("1.18"), D("1.17"), D("1.18")])
        self.assertEqual(shop.refunds.refunded_amount(oid, "cup"), D("3.53"))

    def test_two_then_one(self):
        shop, oid, _ = shipped_order()
        self.assertEqual(shop.refund(oid, "cup", 2).amount, D("2.35"))
        self.assertEqual(shop.refund(oid, "cup", 1).amount, D("1.18"))

    def test_order_status_follows_refunds(self):
        shop, oid, invoice = shipped_order()
        shop.refund(oid, "cup", 1)
        self.assertEqual(shop.orders.get(oid).status, "partially_refunded")
        shop.refund(oid, "cup", 2)
        self.assertEqual(shop.orders.get(oid).status, "partially_refunded")
        shop.refund(oid, "saucer", 1)
        self.assertEqual(shop.orders.get(oid).status, "refunded")
        self.assertEqual(shop.ledger.balance(oid), D("0.00"))
        self.assertEqual(shop.ledger.refunded(oid), invoice.grand_total)


if __name__ == "__main__":
    unittest.main()
