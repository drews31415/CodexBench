import unittest
from datetime import datetime

from locks import LockTable
from sched_errors import LockError
from service import SchedulerService


class ExistingBehaviour(unittest.TestCase):
    def test_overlapping_runs_are_blocked(self):
        service = SchedulerService("2026-03-02T00:30", {"long": lambda context: 50, "ok": lambda context: 5})
        service.add_job("long", "0 * * * *", "long", concurrency_key="db")
        service.add_job("mid", "30 * * * *", "ok", concurrency_key="db")
        service.add_job("free", "30 * * * *", "ok")
        service.tick("2026-03-02T01:30")
        self.assertEqual(service.report().splitlines(), [
            "2026-03-02T01:00 long success: 50 min",
            "2026-03-02T01:30 free success: 5 min",
            "2026-03-02T01:30 mid blocked: db held by long@2026-03-02T01:00",
        ])
        self.assertEqual(service.locks_held("2026-03-02T01:40"), ["db"])

    def test_lock_table_operations(self):
        locks = LockTable()
        start = datetime(2026, 3, 2, 9, 0)
        self.assertTrue(locks.acquire("k", "x", start))
        self.assertFalse(locks.acquire("k", "y", start))
        self.assertFalse(locks.release("k", "y"))
        with self.assertRaises(LockError):
            locks.hold_until("k", "y", start)
        self.assertEqual(locks.describe(), ["k: x since 2026-03-02T09:00 until open"])
        self.assertTrue(locks.release("k", "x"))
        self.assertEqual(locks.held(start), [])

    def test_expire_forgets_old_leases(self):
        locks = LockTable()
        locks.acquire("a", "x", datetime(2026, 3, 2, 9, 0))
        locks.hold_until("a", "x", datetime(2026, 3, 2, 9, 30))
        locks.acquire("b", "y", datetime(2026, 3, 2, 9, 0))
        self.assertEqual(locks.expire(datetime(2026, 3, 2, 10, 0)), ["a"])
        self.assertEqual(locks.held(datetime(2026, 3, 2, 10, 0)), ["b"])


if __name__ == "__main__":
    unittest.main()
