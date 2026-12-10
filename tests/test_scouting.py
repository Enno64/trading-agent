import json
from datetime import date, timedelta

from depot import scouting as sc
from tests.support import TempRoot


def month_ends(start: str, n: int):
    y, m = int(start[:4]), int(start[5:7])
    out = []
    for _ in range(n):
        nxt = date(y + (m == 12), m % 12 + 1, 1)
        d = nxt - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        out.append(d.isoformat())
        y, m = nxt.year, nxt.month
    return out


class PeriodTest(TempRoot):
    def test_periods_and_steps(self):
        self.assertEqual(sc.period("2026-11-30", "Q"), "2026-Q4")
        self.assertEqual(sc.next_period("2026-Q4"), "2027-Q1")
        self.assertEqual(sc.next_period("2026-01", -1), "2025-12")
        rows = [("2026-01-05", 10.0), ("2026-01-20", 20.0), ("2026-02-03", 30.0)]
        self.assertEqual(sc.aggregate(rows, "M", "mean"), [("2026-01", 15.0), ("2026-02", 30.0)])
        self.assertEqual(sc.aggregate([("2026-01", 3.0), ("2026-02", 4.0)], "Q", "sum"), [("2026-Q1", 7.0)])

    def test_changes_pct_and_acceleration(self):
        vals = [("2026-01", 10.0), ("2026-02", 12.0), ("2026-04", 9.0)]
        self.assertEqual(sc.transformed(vals, "pct"), {"2026-02": 12 / 10 - 1})   # no change across a gap
        q = [("2025-Q1", 100.0), ("2025-Q2", 100.0), ("2026-Q1", 110.0), ("2026-Q2", 130.0)]
        out = sc.transformed(q, "yoy_diff")
        self.assertAlmostEqual(out["2026-Q2"], 0.30 - 0.10)                          # growth sped up by 20 points

    def test_counts_from_the_sources(self):
        kev = {"vulnerabilities": [{"dateAdded": "2026-11-03"}, {"dateAdded": "2026-11-20"}, {"dateAdded": "2026-12-01"}]}
        self.assertEqual(sc.kev_counts(kev), {"2026-11": 2, "2026-12": 1})
        csv_text = 'Model,Publication date,Notes\nA,2026-10-02,"x\ny"\nB,2026-10-30,\nC,,\n'
        self.assertEqual(sc.epoch_counts(csv_text), {"2026-10": 2})
        from datetime import datetime, timezone
        t0 = int(datetime(2026, 12, 7, 11, 0, tzinfo=timezone.utc).timestamp())   # 12:00 Berlin
        self.assertEqual(sc.daily_means([t0, t0 + 900, t0 + 3600], [100, 200, None]), {"2026-12-07": 150.0})


class HypothesisTest(TempRoot):
    def setUp(self):
        super().setUp()
        ends = month_ends("2025-01", 23)                  # Jan 2025 .. Nov 2026
        brent, etf, bench = [], [], []
        e = b = 100.0
        for i, d in enumerate(ends):
            up = i % 3 != 0                               # oil up in two of three months
            brent.append((d, 80.0 + (i if up else -i)))
            b *= 1.01
            e *= 1.01 + (0.02 if i and brent[i - 1][1] > (brent[i - 2][1] if i > 1 else 0) else -0.02)
            bench.append((d, round(b, 4)))
            etf.append({"midPrice": round(e, 4), "timestampUtc": d + "T21:00:00Z"})
        sc.write("brent", brent)
        (self.root / "data" / "indices").mkdir(parents=True, exist_ok=True)
        (self.root / "data" / "indices" / "IE00B4L5Y983.csv").write_text(
            "date,close,resolution\n" + "".join(f"{d},{v},monatlich\n" for d, v in bench), encoding="utf-8")
        v = self.root / "data" / "beobachtung" / "verlauf"
        v.mkdir(parents=True, exist_ok=True)
        (v / "IE00BM67HM91.json").write_text(json.dumps({"isin": "IE00BM67HM91", "dataPoints": etf}), encoding="utf-8")

    def test_before_and_since_registration_are_kept_apart(self):
        h = {**sc.SECTORS[0]["hypotheses"][0], "registered": "2026-06-15"}
        out = sc.evaluate(h, "2026-12-09")
        before, after = out["rueckblick"], out["seit_start"]
        self.assertEqual(before["to"], "2026-05")             # pairs start in the month of the indicator
        self.assertEqual(after["from"], "2026-06")
        self.assertGreater(before["n"], 10)
        self.assertEqual(before["agree"], before["n"])        # built so that the ETF follows the oil price
        self.assertFalse(after["enough"])
        self.assertIn("zu wenig Daten (ab 20)", sc.hypothesis_line(out))

    def test_relative_strength_and_running_month(self):
        b = sc.build("2026-12-09")
        energie = b["sectors"][0]
        self.assertEqual(energie["etfs"][0]["isin"], "IE00BM67HM91")
        self.assertIsNotNone(energie["etfs"][0]["m3"])
        brent = energie["indicators"][0]
        self.assertEqual((brent["period"], brent["running"]), ("2026-11", False))


class CatalogTest(TempRoot):
    def test_event_and_capex_checks(self):
        ok = {"id": "a", "date": "2026-12-03", "sector": "cyber", "title": "Kurz", "url": "https://x", "note": "n"}
        self.assertEqual(sc.problems([ok]), [])
        bad = " | ".join(sc.problems([ok, {**ok, "sector": "mond", "title": "x" * 50, "url": "http://x", "note": ""}]))
        for word in ("id doppelt", "sector", "45 Zeichen", "https://", "note fehlt"):
            self.assertIn(word, bad)
        rows = [{"symbol": s, "date": "2026-09-30", "capitalExpenditure": -1e9} for s in sc.HYPERSCALERS]
        rows.append({"symbol": "MSFT", "date": "2026-12-31", "capitalExpenditure": -2e9})   # quarter not complete
        doc = {"source": "FMP, cashflow-statement capitalExpenditure", "rows": rows}
        self.assertEqual(sc.capex_problems(doc), [])
        sc.capex_path().parent.mkdir(parents=True, exist_ok=True)
        sc.capex_path().write_text(json.dumps(doc), encoding="utf-8")
        self.assertEqual(sc.capex_series(), [("2026-Q3", 4.0)])
        self.assertIn("symbol", " ".join(sc.capex_problems({"source": "FMP", "rows": [{"symbol": "NVDA", "date": "2026-09-30",
                                                                                       "capitalExpenditure": 1}]})))
        self.assertIn("source", " ".join(sc.capex_problems({"source": "geschätzt", "rows": []})))


class NameTest(TempRoot):
    def test_hyperion_heading_shows_the_logo_only_once_it_exists(self):
        from depot import mnemosyne
        self.assertEqual(sc.build("2026-12-09")["name"], "Hyperion")
        self.assertNotIn("cid:", mnemosyne._scout_h2())
        logo = self.root / "assets" / "hyperion-96.png"
        logo.parent.mkdir(parents=True, exist_ok=True)
        logo.write_bytes(b"\x89PNG")
        self.assertIn('src="cid:hyperion-logo"', mnemosyne._scout_h2())
        self.assertIn("Hyperion · Trend-Scouting", mnemosyne._scout_h2())


class StageTwoTest(TempRoot):
    def test_transforms_for_rates_and_the_year_before(self):
        self.assertAlmostEqual(sc.transformed([("2026-01", 4.0), ("2026-02", 3.5)], "diff")["2026-02"], -0.5)
        self.assertAlmostEqual(sc.transformed([("2025-01", 100.0), ("2026-01", 110.0)], "yoy")["2026-01"], 0.1)

    def test_six_sectors_and_two_hypotheses_for_ai(self):
        self.assertEqual(sc.SECTOR_KEYS, ("energie", "ki", "cyber", "ruestung", "biotech", "robotik"))
        for s in sc.SECTORS:
            for h in s["hypotheses"]:
                self.assertIn(h["indicator"], sc.INDICATORS)
                self.assertIn(h["etf"], s["etfs"])
                self.assertEqual(h["registered"], "2026-12-09")
            for k in s["indicators"]:
                self.assertIn(k, sc.INDICATORS)
        b = sc.build("2026-12-09")
        ki = next(s for s in b["sectors"] if s["key"] == "ki")
        self.assertEqual([h["id"] for h in ki["hypotheses"]], ["ki-capex", "ki-halbleiter"])
        text = " ".join(sc.lines(b))
        for hid in ("ki-capex", "ki-halbleiter", "ruestung-auftraege", "biotech-zins", "robotik-auftraege"):
            self.assertIn(f"Hypothese {hid}:", text)

    def test_published_with_delay_means_two_months_later(self):
        months = [f"2026-{m:02d}" for m in range(1, 13)]
        sc.write("halbleiter_ip", [(m + "-01", 100.0 + i) for i, m in enumerate(months)])
        h = next(h for s in sc.SECTORS for h in s["hypotheses"] if h["id"] == "ki-halbleiter")
        self.assertEqual(h["lag"], 2)
        self.assertIn("2026-06", sc.transformed(sc.indicator_periods("halbleiter_ip", "M", "2026-12-09"), "pct"))


class EuropeTest(TempRoot):
    def test_eurostat_answer_and_europe_hypothesis(self):
        doc = {"dimension": {"time": {"category": {"index": {"2026-08": 0, "2026-09": 1, "2026-10": 2}}}},
               "value": {"0": 182.0, "1": 195.2}}
        self.assertEqual(sc.eurostat_rows(doc), [("2026-08", 182.0), ("2026-09", 195.2)])   # no value yet for October
        r = next(s for s in sc.SECTORS if s["key"] == "ruestung")
        h = next(h for h in r["hypotheses"] if h["id"] == "ruestung-europa")
        self.assertEqual((h["lag"], h["etf"]), (3, "IE0002Y8CX98"))
        self.assertIn("IE0002Y8CX98", r["etfs"])


class TailwindTest(TempRoot):
    def test_score_from_trend_and_data(self):
        s = {"key": "x", "tailwind": {"zins10": -1, "pharma": 1}}
        sc.write("zins10", [("2025-10-15", 4.0), ("2026-10-15", 4.5)])      # rates up: headwind for biotech
        sc.write("pharma", [("2025-10-01", 100.0), ("2026-10-01", 110.0)])  # production up: tailwind
        tw = sc.tailwind(s, [{"m3": 0.04, "m6": 0.0}], "2026-11-20")
        self.assertEqual([p["value"] for p in tw["parts"]], [55, 50])        # trend +2 % → 55; data 1 of 2
        self.assertEqual((tw["value"], tw["zone"], tw["complete"]), (52, "neutral", True))
        only = sc.tailwind(s, [{"m3": None, "m6": None}], "2026-11-20")
        self.assertFalse(only["complete"])

    def test_scores_are_saved_and_measured_later(self):
        sc.save_scores({"date": "2026-12-11", "sectors": [{"key": "ki", "tailwind": {"value": 72}}]})
        sc.save_scores({"date": "2026-12-11", "sectors": [{"key": "ki", "tailwind": {"value": 70}}]})   # same day: replaced
        self.assertEqual([(r["date"], r["sector"], r["value"]) for r in sc.read_scores()], [("2026-12-11", "ki", "70")])
        t = sc.tailwind_track("ki", "IE00BMC38736", "2026-12-20")
        self.assertEqual((t["n"], t["agree"]), (0, 0))                      # 91 days have not passed yet

    def test_watchlist_levels_and_suggestions(self):
        w = self.root / "research" / "watchlist.md"
        w.parent.mkdir(parents=True, exist_ok=True)
        w.write_text("## Kandidat\n\n– keiner –\n\n## Beobachten\n\n| Wert | ISIN |\n|---|---|\n| ASML | NL0010273215 |\n"
                     "\n## Kein Kandidat\n\n| Wert | ISIN |\n|---|---|\n| NVIDIA | US67066G1040 |\n", encoding="utf-8")
        self.assertEqual(sc.watchlist_levels(), {"NL0010273215": "Beobachten", "US67066G1040": "Kein Kandidat"})
        ok = {"sector": "ruestung", "name": "Rheinmetall", "isin": "DE0007030009", "reason": "x", "added": "2026-12-09"}
        self.assertEqual(sc.suggestion_problems([ok]), [])
        bad = " ".join(sc.suggestion_problems([ok, ok, {**ok, "isin": "NL0000235190", "sector": "mond"}], {"NL0000235190"}))
        for word in ("doppelt", "Universum", "sector"):
            self.assertIn(word, bad)
        taken = {**ok, "accepted": "2026-12-09"}
        self.assertEqual(sc.suggestion_problems([taken], {"DE0007030009"}), [])          # taken into the universe
        self.assertIn("nicht im Universum", " ".join(sc.suggestion_problems([taken], {"NL0000235190"})))
        self.assertIn("accepted ist kein Datum", " ".join(sc.suggestion_problems([{**ok, "accepted": "bald"}])))
