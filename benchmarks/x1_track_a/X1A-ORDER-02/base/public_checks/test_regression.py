import unittest
from decimal import Decimal as D

from order_errors import InvalidTransition, RefundError
from shop import Shop


class ExistingBehaviour(unittest.TestCase):
    def setUp(self):
        self.shop = Shop()
        self.shop.stock("cup", "Cup", "0.99", 10)
        self.shop.stock("saucer", "Saucer", "2.00", 10)

    def test_refund_needs_a_shipped_order(self):
        order, _ = self.shop.checkout("c1", "DE", {"cup": 3})
        with self.assertRaises(RefundError):
            self.shop.refund(order.order_id, "cup", 1)
        self.assertEqual(self.shop.orders.get(order.order_id).status, "paid")

    def test_single_full_refund_and_limits(self):
        order, invoice = self.shop.checkout("c1", "DE", {"cup": 3, "saucer": 1})
        self.shop.ship(order.order_id)
        refund = self.shop.refund(order.order_id, "cup", 3)
        self.assertEqual(refund.amount, invoice.line("cup").total)
        with self.assertRaises(RefundError):
            self.shop.refund(order.order_id, "cup", 1)
        with self.assertRaises(RefundError):
            self.shop.refund(order.order_id, "saucer", 2)
        with self.assertRaises(RefundError):
            self.shop.refund(order.order_id, "spoon", 1)
        self.assertEqual([e.kind for e in self.shop.ledger.entries(order.order_id)], ["charge", "refund"])

    def test_restock(self):
        order, _ = self.shop.checkout("c1", "DE", {"cup": 3, "saucer": 1})
        self.shop.ship(order.order_id)
        self.assertEqual(self.shop.inventory.on_hand("cup"), 7)
        self.shop.refund(order.order_id, "cup", 2)
        self.assertEqual(self.shop.inventory.on_hand("cup"), 9)
        self.shop.refund(order.order_id, "saucer", 1, restock=False)
        self.assertEqual(self.shop.inventory.on_hand("saucer"), 9)

    def test_other_transitions(self):
        order, _ = self.shop.checkout("c1", "DE", {"cup": 1})
        self.shop.ship(order.order_id)
        with self.assertRaises(InvalidTransition):
            self.shop.ship(order.order_id)
        with self.assertRaises(InvalidTransition):
            self.shop.orders.cancel(order.order_id)
        draft = self.shop.draft("c2", "DE", {"saucer": 2})
        self.shop.orders.place(draft.order_id)
        self.assertEqual(self.shop.inventory.reserved("saucer"), 2)
        self.shop.orders.cancel(draft.order_id)
        self.assertEqual(self.shop.inventory.reserved("saucer"), 0)
        self.assertEqual([s for s, _ in self.shop.orders.get(draft.order_id).history],
                         ["draft", "placed", "cancelled"])


if __name__ == "__main__":
    unittest.main()
