import unittest
from datetime import datetime, timezone

from depot import ausfall


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


class WatchTest(unittest.TestCase):
    WINTER, SUMMER = "45 22 * * 1-5", "45 21 * * 1-5"

    def test_only_the_firing_at_23_45_berlin_checks(self):
        self.assertEqual(ausfall.due_day(self.WINTER, utc(2026, 12, 9, 22, 47)), "2026-12-09")   # 23:45 CET
        self.assertIsNone(ausfall.due_day(self.SUMMER, utc(2026, 12, 9, 21, 46)))               # 22:45 CET: too early
        self.assertEqual(ausfall.due_day(self.SUMMER, utc(2027, 6, 9, 21, 46)), "2027-06-09")   # 23:45 CEST
        self.assertIsNone(ausfall.due_day(self.WINTER, utc(2027, 6, 9, 22, 46)))                # 00:45 CEST: skip

    def test_late_start_keeps_the_berlin_date_of_the_run(self):
        self.assertEqual(ausfall.due_day(self.WINTER, utc(2026, 12, 10, 0, 20)), "2026-12-09")  # started 1,5 h late
        self.assertEqual(ausfall.due_day(None, utc(2026, 12, 10, 7, 0)), "2026-12-09")         # by hand next morning
        self.assertEqual(ausfall.due_day(None, utc(2026, 12, 9, 22, 30)), "2026-12-09")        # by hand, 23:30 CET

    def test_decision(self):
        log = ["Nachrichten 2026-12-09 17:08", "Tageslauf 2026-12-08"]
        self.assertTrue(ausfall.missing("2026-12-09", log))
        self.assertFalse(ausfall.missing("2026-12-08", log))
        self.assertFalse(ausfall.missing("2026-12-24", log))                  # Xetra closed: no run expected
        self.assertFalse(ausfall.missing("2026-12-31", log))
        self.assertEqual(ausfall.check(self.SUMMER, utc(2026, 12, 9, 21, 46), log), (None, False))
        self.assertEqual(ausfall.check(self.WINTER, utc(2026, 12, 9, 22, 47), log), ("2026-12-09", True))
        self.assertEqual(ausfall.check(None, utc(2026, 12, 9, 12, 0), log, day="2026-12-08"), ("2026-12-08", False))
        subject, text = ausfall.warning("2026-12-09")
        self.assertEqual(subject, "Metis · Tageslauf 2026-12-09 fehlt")
        self.assertIn("09.12.2026", text)


if __name__ == "__main__":
    unittest.main()
