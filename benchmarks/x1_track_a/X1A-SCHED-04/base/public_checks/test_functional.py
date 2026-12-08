import unittest
from datetime import datetime

from service import SchedulerService


def make(start):
    return SchedulerService(start, {"ok": lambda context: 1})


class SameSlotDependencies(unittest.TestCase):
    def test_upstream_runs_first(self):
        service = make("2026-03-02T00:30")
        service.add_job("load", "0 * * * *", "ok")
        service.add_job("a-report", "0 * * * *", "ok", after=("load",))
        service.tick("2026-03-02T02:00")
        self.assertEqual(service.report().splitlines(), [
            "2026-03-02T01:00 load success: 1 min",
            "2026-03-02T01:00 a-report success: 1 min",
            "2026-03-02T02:00 load success: 1 min",
            "2026-03-02T02:00 a-report success: 1 min",
        ])

    def test_success_must_be_for_the_same_time(self):
        service = make("2026-03-01T23:30")
        service.add_job("daily", "0 0 * * *", "ok")
        service.add_job("hourly", "0 * * * *", "ok", after=("daily",))
        service.tick("2026-03-02T01:00")
        self.assertEqual(service.report().splitlines(), [
            "2026-03-02T00:00 daily success: 1 min",
            "2026-03-02T00:00 hourly success: 1 min",
            "2026-03-02T01:00 hourly upstream_failed: daily",
        ])

    def test_order_within_a_slot(self):
        service = make("2026-03-02T00:30")
        for name in ("a", "c", "d"):
            service.add_job(name, "0 1 * * *", "ok")
        service.add_job("b", "0 1 * * *", "ok", after=("c",))
        records = service.tick("2026-03-02T01:00")
        self.assertEqual([r.job for r in records], ["a", "c", "b", "d"])

    def test_history_find(self):
        service = make("2026-03-02T00:30")
        service.add_job("load", "0 * * * *", "ok")
        service.tick("2026-03-02T02:00")
        self.assertEqual(service.history.find("load", datetime(2026, 3, 2, 1, 0)).finished, datetime(2026, 3, 2, 1, 1))
        self.assertIsNone(service.history.find("load", datetime(2026, 3, 2, 1, 30)))


if __name__ == "__main__":
    unittest.main()
