import unittest
from datetime import date, datetime

from cronexpr import parse
from planner import occurrences, runs_per_day
from sched_errors import CronSyntaxError
from service import SchedulerService


class ExistingBehaviour(unittest.TestCase):
    def test_single_restricted_day_field(self):
        mondays = occurrences(parse("30 8 * * MON"), datetime(2026, 3, 1), datetime(2026, 3, 31))
        self.assertEqual([m.day for m in mondays], [2, 9, 16, 23, 30])
        thirteenth = parse("0 0 13 * *")
        self.assertEqual(thirteenth.next_after(datetime(2026, 3, 13)), datetime(2026, 4, 13))

    def test_errors_and_macros(self):
        for text in ("0 0 * * 8", "61 * * * *", "0 0 0 * *", "* * * *", "0 0 5-1 * *"):
            with self.assertRaises(CronSyntaxError):
                parse(text)
        self.assertEqual(parse("@weekly").describe(), "minute=0 hour=0 day=* month=* weekday=0")
        self.assertEqual(parse("*/20 9-17 * JAN-MAR 1-5").describe(),
                         "minute=0,20,40 hour=9-17 day=* month=1-3 weekday=1-5")

    def test_runs_per_day(self):
        counts = runs_per_day(parse("@hourly"), date(2026, 3, 1), date(2026, 3, 2))
        self.assertEqual(counts, {date(2026, 3, 1): 24, date(2026, 3, 2): 24})

    def test_service_upcoming(self):
        service = SchedulerService("2026-03-01T00:00", {"noop": lambda context: 0})
        service.add_job("b", "0 6 * * *", "noop")
        service.add_job("a", "0 6 * * *", "noop")
        self.assertEqual(service.upcoming(3), [("2026-03-01T06:00", "a"), ("2026-03-01T06:00", "b"),
                                               ("2026-03-02T06:00", "a")])


if __name__ == "__main__":
    unittest.main()
