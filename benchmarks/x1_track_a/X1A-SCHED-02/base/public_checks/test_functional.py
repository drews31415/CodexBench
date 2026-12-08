import unittest
from datetime import datetime

from blackout import BlackoutCalendar
from service import SchedulerService


class BlackoutDeferral(unittest.TestCase):
    def test_runs_are_deferred_and_merged(self):
        service = SchedulerService("2026-03-02T00:40", {"ok": lambda context: 0})
        service.add_job("sync", "*/10 * * * *", "ok")
        service.add_blackout("01:00-01:30", "maint")
        service.tick("2026-03-02T01:40")
        self.assertEqual(service.report().splitlines(), [
            "2026-03-02T00:50 sync success: 0 min",
            "2026-03-02T01:00 sync deferred: blackout maint",
            "2026-03-02T01:10 sync deferred: blackout maint",
            "2026-03-02T01:20 sync deferred: blackout maint",
            "2026-03-02T01:30 sync success (deferred from 2026-03-02T01:00): 0 min",
            "2026-03-02T01:40 sync success: 0 min",
        ])
        self.assertEqual(service.history.counts(), {"success": 3, "deferred": 3})

    def test_deferred_run_waits_for_a_later_tick(self):
        seen = []
        service = SchedulerService("2026-03-02T00:00", {"ok": lambda context: seen.append(context.deferred_from)})
        service.add_job("nightly", "0 1 * * *", "ok")
        service.add_blackout("01:00-01:30", "maint")
        service.tick("2026-03-02T01:10")
        self.assertEqual([(r.job_name, r.scheduled_for) for r in service.scheduler.pending()],
                         [("nightly", datetime(2026, 3, 2, 1, 30))])
        records = service.tick("2026-03-02T02:00")
        self.assertEqual([(r.status, r.deferred_from) for r in records], [("success", datetime(2026, 3, 2, 1, 0))])
        self.assertEqual(seen, [datetime(2026, 3, 2, 1, 0)])

    def test_next_open_skips_chained_windows(self):
        calendar = BlackoutCalendar(["22:00-24:00", "00:00-00:30", "05:00-06:00"])
        calendar.add("05:30-07:00")
        self.assertEqual(calendar.next_open(datetime(2026, 3, 2, 23, 0)), datetime(2026, 3, 3, 0, 30))
        self.assertEqual(calendar.next_open(datetime(2026, 3, 2, 5, 15)), datetime(2026, 3, 2, 7, 0))


if __name__ == "__main__":
    unittest.main()
