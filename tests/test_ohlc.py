import io
import json
from contextlib import redirect_stderr, redirect_stdout

from depot.__main__ import main
from depot.prices import day_points
from tests.support import BENCH, SAP, TempRoot


def chart(isin, points):
    return {"isin": isin, "timeframe": "one_day", "currency": "EUR",
            "dataPoints": [{"midPrice": p, "timestampUtc": t} for t, p in points]}


class DayPointsTest(TempRoot):
    def test_only_points_of_the_berlin_day_in_time_order(self):
        c = chart(BENCH, [("2026-11-30T08:00:00.000Z", 101.0), ("2026-11-27T21:58:52.000Z", 99.0),
                          ("2026-11-30T05:00:56.000Z", 100.0), ("2026-11-30T23:30:00.000Z", 120.0)])
        # 23:30 UTC is already 1 December in Berlin
        self.assertEqual(day_points(c, "2026-11-30"), [100.0, 101.0])


class OhlcCommandTest(TempRoot):
    def write(self, rel, data):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(err):
            try:
                main(list(args))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def prices(self):
        return json.loads((self.root / "data/prices/2026-11-30.json").read_text(encoding="utf-8"))["prices"]

    def test_fills_open_high_low_and_keeps_close(self):
        self.write("data/prices/2026-11-30.json",
                   {"date": "2026-11-30", "source": "Test", "prices": {BENCH: {"close": 100.5}, SAP: {"close": 50.0}}})
        self.write("data/charts/2026-11-30/IE00B4L5Y983.json",
                   chart(BENCH, [("2026-11-30T05:00:00Z", 100.0), ("2026-11-30T12:00:00Z", 102.0),
                                 ("2026-11-30T15:00:00Z", 99.0)]))
        code, out, _ = self.cli("ohlc", "2026-11-30")
        self.assertEqual(code, 0)
        self.assertEqual(self.prices()[BENCH], {"close": 100.5, "open": 100.0, "high": 102.0, "low": 99.0})
        self.assertEqual(self.prices()[SAP], {"close": 50.0})
        self.cli("settle", "2026-11-30")           # the enriched file passes the price checks

    def test_close_outside_the_points_widens_high_and_low(self):
        self.write("data/prices/2026-11-30.json",
                   {"date": "2026-11-30", "source": "Test", "prices": {BENCH: {"close": 104.0}}})
        self.write("data/charts/2026-11-30/b.json", chart(BENCH, [("2026-11-30T09:00:00Z", 101.0)]))
        self.cli("ohlc", "2026-11-30")
        self.assertEqual(self.prices()[BENCH], {"close": 104.0, "open": 101.0, "high": 104.0, "low": 101.0})

    def test_chart_without_points_of_the_day_is_an_error(self):
        self.write("data/prices/2026-11-30.json",
                   {"date": "2026-11-30", "source": "Test", "prices": {BENCH: {"close": 100.0}}})
        self.write("data/charts/2026-11-30/b.json", chart(BENCH, [("2026-11-27T09:00:00Z", 101.0)]))
        code, _, err = self.cli("ohlc", "2026-11-30")
        self.assertEqual(code, 1)
        self.assertIn("keine Punkte vom 2026-11-30", err)
        self.assertEqual(self.prices()[BENCH], {"close": 100.0})

    def test_existing_different_values_are_not_overwritten(self):
        self.write("data/prices/2026-11-30.json", {"date": "2026-11-30", "source": "Test",
                   "prices": {BENCH: {"open": 98.0, "high": 103.0, "low": 97.0, "close": 100.0}}})
        self.write("data/charts/2026-11-30/b.json", chart(BENCH, [("2026-11-30T09:00:00Z", 101.0)]))
        code, _, err = self.cli("ohlc", "2026-11-30")
        self.assertEqual(code, 1)
        self.assertIn("nicht überschrieben", err)
        self.assertEqual(self.prices()[BENCH]["open"], 98.0)

    def test_isin_outside_the_universe_and_missing_close(self):
        self.write("data/prices/2026-11-30.json",
                   {"date": "2026-11-30", "source": "Test", "prices": {BENCH: {"close": 100.0}}})
        self.write("data/charts/2026-11-30/x.json", chart("US0000000000", [("2026-11-30T09:00:00Z", 1.0)]))
        self.write("data/charts/2026-11-30/s.json", chart(SAP, [("2026-11-30T09:00:00Z", 50.0)]))
        code, _, err = self.cli("ohlc", "2026-11-30")
        self.assertEqual(code, 1)
        self.assertIn("nicht im Universum", err)
        self.assertIn("kein Schlusskurs", err)
