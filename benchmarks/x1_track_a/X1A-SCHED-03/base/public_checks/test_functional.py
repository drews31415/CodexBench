import unittest
from datetime import datetime

from locks import LockTable
from service import SchedulerService


def boom(context):
    raise RuntimeError("disk full")


class LockRelease(unittest.TestCase):
    def test_failed_run_releases_its_lock(self):
        service = SchedulerService("2026-03-02T00:30", {"boom": boom, "ok": lambda context: 30})
        service.add_job("a", "0 * * * *", "boom", concurrency_key="db")
        service.add_job("b", "5 * * * *", "ok", concurrency_key="db")
        service.tick("2026-03-02T01:10")
        self.assertEqual(service.report().splitlines(), [
            "2026-03-02T01:00 a failed: RuntimeError: disk full",
            "2026-03-02T01:05 b success: 30 min",
        ])

    def test_timeout_holds_until_the_cut_off(self):
        service = SchedulerService("2026-03-02T00:30", {"slow": lambda context: 90, "ok": lambda context: 30})
        service.add_job("t", "0 * * * *", "slow", concurrency_key="k", timeout_minutes=20)
        service.add_job("u", "20 * * * *", "ok", concurrency_key="k")
        service.tick("2026-03-02T02:00")
        self.assertEqual([record.line() for record in service.history.records()], [
            "2026-03-02T01:00 t timeout: stopped after 20 min",
            "2026-03-02T01:20 u success: 30 min",
            "2026-03-02T02:00 t timeout: stopped after 20 min",
        ])
        self.assertEqual(service.locks_held("2026-03-02T02:19"), ["k"])
        self.assertEqual(service.locks_held("2026-03-02T02:20"), [])

    def test_lease_end_is_exclusive(self):
        locks = LockTable()
        self.assertTrue(locks.acquire("k", "x", datetime(2026, 3, 2, 10, 0)))
        locks.hold_until("k", "x", datetime(2026, 3, 2, 10, 5))
        self.assertEqual(locks.holder("k", datetime(2026, 3, 2, 10, 4)), "x")
        self.assertIsNone(locks.holder("k", datetime(2026, 3, 2, 10, 5)))
        self.assertTrue(locks.acquire("k", "y", datetime(2026, 3, 2, 10, 5)))


if __name__ == "__main__":
    unittest.main()
