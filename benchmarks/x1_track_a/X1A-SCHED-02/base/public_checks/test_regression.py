import unittest
from datetime import date, datetime

from blackout import BlackoutCalendar, parse_window
from sched_errors import BlackoutError
from service import SchedulerService


class ExistingBehaviour(unittest.TestCase):
    def test_runs_outside_windows(self):
        service = SchedulerService("2026-03-02T00:00", {"ok": lambda context: 2})
        service.add_job("load", "0 * * * *", "ok", concurrency_key="db")
        service.add_job("report", "0 * * * *", "ok", after=("load",))
        service.add_blackout("Sat,Sun 00:00-24:00", "weekend")
        service.tick("2026-03-02T02:00")
        self.assertEqual(service.report().splitlines(), [
            "2026-03-02T01:00 load success: 2 min",
            "2026-03-02T01:00 report success: 2 min",
            "2026-03-02T02:00 load success: 2 min",
            "2026-03-02T02:00 report success: 2 min",
        ])

    def test_calendar_helpers(self):
        calendar = BlackoutCalendar(["01:00-02:00", "01:30-03:00", "Sun 10:00-11:00"])
        self.assertEqual(calendar.blocked_minutes(date(2026, 3, 2)), 120)
        self.assertEqual(calendar.blocked_minutes(date(2026, 3, 1)), 180)
        self.assertEqual(calendar.describe(), ["01:00-02:00 (01:00-02:00)", "01:30-03:00 (01:30-03:00)",
                                               "Sun 10:00-11:00 (10:00-11:00)"])
        self.assertEqual(calendar.next_open(datetime(2026, 3, 2, 4, 0)), datetime(2026, 3, 2, 4, 0))
        self.assertEqual(calendar.next_open(datetime(2026, 3, 1, 10, 59)), datetime(2026, 3, 1, 11, 0))

    def test_parse_errors(self):
        for text in ("03:00-01:00", "1:00", "Xyz 01:00-02:00", "01:00-24:01"):
            with self.assertRaises(BlackoutError):
                parse_window(text)

    def test_service_next_open(self):
        service = SchedulerService("2026-03-02T00:00")
        service.add_blackout("09:00-09:15")
        self.assertEqual(service.next_open("2026-03-02T09:05"), "2026-03-02T09:15")


if __name__ == "__main__":
    unittest.main()
