import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from depot import guard, kalender, mnemosyne
from depot.__main__ import main
from tests.support import BENCH, TempRoot


class CalendarTest(unittest.TestCase):
    def test_christmas_and_new_year(self):
        self.assertFalse(kalender.xetra_open("2026-12-24"))
        self.assertTrue(kalender.nyse_open("2026-12-24"))           # NYSE closes early, but trades
        self.assertFalse(kalender.xetra_open("2026-12-25") or kalender.nyse_open("2026-12-25"))
        self.assertFalse(kalender.xetra_open("2026-12-31"))
        self.assertTrue(kalender.nyse_open("2026-12-31"))
        self.assertFalse(kalender.news_day("2027-01-01"))
        self.assertTrue(kalender.news_day("2026-12-24"))
        self.assertTrue(kalender.is_trading_day("2026-05-25"))       # Whit Monday: Xetra trades, NYSE (Memorial Day) not
        self.assertFalse(kalender.nyse_open("2026-05-25"))
        self.assertEqual(kalender.closed_reason("2026-12-26"), "Samstag")

    def test_week_close(self):
        self.assertEqual(kalender.last_trading_day_of_week("2026-12-21"), "2026-12-23")    # KW 52
        self.assertEqual(kalender.last_trading_day_of_week("2026-12-28"), "2026-12-30")    # KW 53
        self.assertEqual(kalender.last_trading_day_of_week("2026-12-07"), "2026-12-11")
        self.assertEqual(kalender.last_trading_day_of_week("2027-03-22"), "2027-03-25")    # Good Friday 2027
        self.assertEqual(kalender.first_trading_day_of_week("2027-03-30"), "2027-03-30")   # Easter Monday 2027
        self.assertTrue(kalender.is_week_close("2026-12-23"))
        self.assertFalse(kalender.is_week_close("2026-12-24"))
        self.assertFalse(kalender.is_week_close("2026-12-22"))
        self.assertEqual(kalender.previous_trading_day("2027-01-04"), "2026-12-30")

    def test_titles_and_missing_reports_skip_holidays(self):
        self.assertEqual(mnemosyne.title("2026-12-23"), "Mnemosyne · Wochenrückblick KW 52 (21.12.–23.12.2026)")
        self.assertEqual(mnemosyne.title("2026-12-30"), "Mnemosyne · Wochenrückblick KW 53 (28.12.–30.12.2026)")
        self.assertEqual(guard.missing_reports("2026-12-30", "2026-11-26", {"2026-12-28"}), ["2026-12-29"])
        self.assertEqual(guard.missing_reports("2027-01-08", "2026-11-26", set()),
                         ["2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07"])
        self.assertEqual(guard.missing_reports("2027-03-30", "2026-11-26", set()), [])  # Monday is Easter Monday

    def test_uncovered_year_says_so(self):
        self.assertTrue(any("2028" in line for line in kalender.lines("2028-03-01")))


class HolidayRunTest(TempRoot):
    def write(self, rel, data):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            main(list(args))
        return out.getvalue()

    def test_status_on_christmas_eve_and_new_years_eve(self):
        for day in ("2026-12-24", "2026-12-31"):
            out = self.cli("status", day)
            self.assertTrue(out.startswith(f"Kein Handelstag laut Kalender: {day}"), out)

    def test_no_benchmark_price_no_settlement(self):
        self.write("data/prices/2026-12-23.json", {"date": "2026-12-23", "source": "Test", "prices": {BENCH: {"close": 100.0}}})
        self.cli("settle", "2026-12-23")
        self.write("data/prices/2026-12-24.json", {"date": "2026-12-24", "source": "Test", "prices": {}})
        with self.assertRaises(SystemExit):                     # without a benchmark price nothing is settled
            self.cli("settle", "2026-12-24")
        self.assertEqual(len((self.root / "state" / "equity.csv").read_text().splitlines()), 2)

    def test_week_close_on_wednesday_before_christmas(self):
        self.write("data/prices/2026-12-22.json", {"date": "2026-12-22", "source": "Test", "prices": {BENCH: {"close": 100.0}}})
        self.cli("settle", "2026-12-22")
        self.write("decisions/2026-12-22.json", {"date": "2026-12-22", "tldr": ["x"], "summary": "x", "targets": []})
        self.cli("plan", "2026-12-22")
        self.cli("report", "2026-12-22")
        self.assertFalse((self.root / "reports" / "2026-12-22-mnemosyne.md").exists())
        self.write("data/prices/2026-12-23.json", {"date": "2026-12-23", "source": "Test", "prices": {BENCH: {"close": 101.0}}})
        self.cli("settle", "2026-12-23")
        self.write("decisions/2026-12-23.json", {"date": "2026-12-23", "tldr": ["x"], "summary": "x", "targets": [],
                                                 "review": {"confirmed": [], "refuted": [], "open": [], "conclusion": "y"}})
        self.cli("plan", "2026-12-23")
        text = self.cli("report", "2026-12-23")
        review = (self.root / "reports" / "2026-12-23-mnemosyne.md").read_text(encoding="utf-8")
        self.assertTrue(review.startswith("# Mnemosyne · Wochenrückblick KW 52 (21.12.–23.12.2026)"))
        self.assertIn("## Betrieb diese Woche\n- Alle Tagesläufe der Woche vorhanden", text)   # checked at the week close


if __name__ == "__main__":
    unittest.main()
