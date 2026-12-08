import unittest
from datetime import datetime

from cronexpr import parse
from planner import next_runs, occurrences


class DayOrSemantics(unittest.TestCase):
    def test_day_or_weekday(self):
        expr = parse("0 9 1 * MON")
        self.assertTrue(expr.matches(datetime(2026, 3, 2, 9, 0)))
        self.assertTrue(expr.matches(datetime(2026, 4, 1, 9, 0)))
        self.assertFalse(expr.matches(datetime(2026, 3, 3, 9, 0)))
        self.assertEqual(expr.next_after(datetime(2026, 3, 2, 9, 0)), datetime(2026, 3, 9, 9, 0))

    def test_star_step_keeps_and(self):
        expr = parse("0 0 */2 * MON")
        self.assertTrue(expr.matches(datetime(2026, 3, 9)))
        self.assertFalse(expr.matches(datetime(2026, 3, 16)))
        self.assertFalse(expr.matches(datetime(2026, 3, 3)))

    def test_planner_agrees(self):
        expr = parse("0 9 1,15 * FRI")
        found = occurrences(expr, datetime(2026, 3, 1), datetime(2026, 3, 31, 23, 59))
        self.assertEqual([m.day for m in found], [1, 6, 13, 15, 20, 27])
        self.assertEqual(next_runs(expr, datetime(2026, 3, 1), 6), found)

    def test_weekday_seven_is_sunday(self):
        self.assertEqual(parse("0 0 * * 7").weekdays, frozenset({0}))
        self.assertEqual(parse("0 0 * * 5-7").weekdays, frozenset({5, 6, 0}))
        self.assertTrue(parse("0 0 * * 7").matches(datetime(2026, 3, 1)))


if __name__ == "__main__":
    unittest.main()
