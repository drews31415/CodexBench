import unittest
from datetime import datetime

from runqueue import RunQueue, RunRequest
from service import SchedulerService


class ExistingBehaviour(unittest.TestCase):
    def test_status_uses_the_last_record(self):
        service = SchedulerService("2026-03-02T00:30", {"ok": lambda context: 0})
        service.add_job("b", "*/30 * * * *", "ok")
        service.add_job("a", "0 * * * *", "ok")
        records = service.tick("2026-03-02T01:30")
        self.assertEqual([(r.job, r.scheduled_for.minute) for r in records], [("a", 0), ("b", 0), ("b", 30)])
        self.assertEqual(service.status("a"), {"job": "a", "enabled": True, "last_status": "success",
                                               "last_run": "2026-03-02T01:00", "next_run": "2026-03-02T02:00"})

    def test_run_queue(self):
        queue = RunQueue()
        queue.push(RunRequest("b", datetime(2026, 3, 2, 1)))
        queue.push(RunRequest("a", datetime(2026, 3, 2, 2)))
        queue.push(RunRequest("a", datetime(2026, 3, 2, 1)))
        self.assertEqual([(r.job_name, r.scheduled_for.hour) for r in queue.pending()], [("a", 1), ("b", 1), ("a", 2)])
        self.assertEqual(queue.pop_due(datetime(2026, 3, 2, 1)).job_name, "a")
        self.assertEqual(queue.discard("a"), 1)
        self.assertEqual(len(queue), 1)
        self.assertIsNone(queue.pop_due(datetime(2026, 3, 2, 0)))

    def test_removed_job_requests_are_dropped(self):
        service = SchedulerService("2026-03-02T00:30", {"ok": lambda context: 0})
        service.add_job("gone", "0 * * * *", "ok")
        service.remove_job("gone")
        self.assertEqual(service.tick("2026-03-02T02:00"), [])


if __name__ == "__main__":
    unittest.main()
