import json
import math
from datetime import date, timedelta

from depot import ereignisse as ev
from tests.support import TempRoot


def daily(start: str, values, res="täglich"):
    d, out = date.fromisoformat(start), []
    for v in values:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append((d.isoformat(), float(v), res))
        d += timedelta(days=1)
    return out


class ReactionTest(TempRoot):
    def test_daily_reaction_steps_and_low(self):
        rows = daily("2026-03-02", [100, 100, 90, 95, 96, 97, 98, 99] + [100] * 20)   # event on Wed 04.03.
        r = ev.reaction(rows, "2026-03-04")
        self.assertEqual(r["base"], "2026-03-03")
        self.assertEqual(r["r1"], -0.1)
        self.assertEqual(r["r5"], -0.02)
        self.assertEqual(r["low"], -0.1)

    def test_coarse_series_give_no_one_day_reaction(self):
        rows = daily("2026-03-02", [100] * 30, res="2-tägig")[::2]
        r = ev.reaction(rows, "2026-03-10")
        self.assertIsNone(r["r1"])
        self.assertIsNotNone(r["r5"])
        monthly = [("2025-01-31", 100.0, "monatlich"), ("2025-02-28", 90.0, "monatlich")]
        self.assertIsNone(ev.reaction(monthly, "2025-02-10"))          # last point more than 5 days before

    def test_recurring_dates_widen_only_when_the_data_say_so(self):
        quiet = [100 * math.exp(0.001 * (i % 2)) for i in range(200)]
        rows = daily("2025-01-01", quiet)
        dates = [rows[i][0] for i in range(10, 200, 20)]                 # ten "decision days"
        calm = ev.recurring_check(rows, dates)
        self.assertFalse(calm["widen"])
        loud = list(rows)
        for i in range(10, 200, 20):                                     # make those days jump 3 %
            loud[i] = (loud[i][0], loud[i - 1][1] * 1.03, "täglich")
        chk = ev.recurring_check(loud, dates)
        self.assertTrue(chk["widen"])
        self.assertEqual((chk["max_move"], chk["up"]), (0.03, 10))
        few = ev.recurring_check(loud, dates[:3])
        self.assertFalse(few["widen"])                                   # too few cases

    def test_corridor_grows_and_bumps_on_dates(self):
        band = ev.corridor("2026-12-01", 100.0, 0.01, {"2026-12-09": 0.0004})
        self.assertEqual(len(band), ev.HORIZON + 1)
        self.assertLess(band[-1]["lo95"], band[-1]["lo68"])
        hi = {b["date"]: b["hi68"] for b in band}
        normal_step = hi["2026-12-08"] - hi["2026-12-07"]
        bump_step = hi["2026-12-09"] - hi["2026-12-08"]
        self.assertGreater(bump_step, 3 * normal_step)                   # the decision day widens the band
        self.assertEqual(ev.corridor("2026-12-01", 100.0, 0.01, {})[1]["hi68"], round(100 * math.exp(0.01), 2))

    def test_upcoming_reads_only_the_macro_table(self):
        p = self.root / "research" / "termine.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# Makro\n| Datum | Termin | Quelle | Status |\n|---|---|---|---|\n"
                     "| 08.–09.12.2026 | FOMC-Sitzung | https://x | bestätigt |\n"
                     "| 08.01.2027 | Arbeitsmarkt | https://x | unbestätigt (Suche) |\n\n## Branchen-Termine\n"
                     "| 09.12.2026 | Broadcom | NVIDIA | https://x | bestätigt |\n", encoding="utf-8")
        up = ev.upcoming("2026-12-01", "2027-03-01")
        self.assertEqual([(u["date"], u["status"]) for u in up], [("2026-12-09", "bestätigt"), ("2027-01-08", "unbestätigt")])

    def test_catalog_problems(self):
        cat = {"events": [{"id": "a", "date": "2026-13-01", "title": "x" * 50, "sector": "Sport", "url": "http://x"}],
               "scenarios": [{"radar": "r", "analog": "fehlt"}]}
        bad = " | ".join(ev.problems(cat))
        for word in ("kein Datum", "sector", "url", "title", "Vergleichsfall"):
            self.assertIn(word, bad)

    def test_build_and_update_from_price_file(self):
        rows = daily("2026-06-01", [100 + i * 0.1 for i in range(130)])
        ev.write("IE00B4L5Y983", rows)
        last = rows[-1][0]
        nxt = ev.bdays_after(last, 1)
        (self.root / "data" / "prices").mkdir(parents=True, exist_ok=True)
        (self.root / "data" / "prices" / f"{nxt}.json").write_text(json.dumps(
            {"date": nxt, "prices": {"IE00B4L5Y983": {"close": 120.0}}}), encoding="utf-8")
        ev._fred = lambda sid, start, end: []                            # no network in tests
        ev.update(nxt)
        self.assertEqual(ev.read("IE00B4L5Y983")[-1], (nxt, 120.0, "täglich"))
        (self.root / "research").mkdir(exist_ok=True)
        (self.root / "research" / "ereignisse.json").write_text(json.dumps({"events": [
            {"id": "e", "date": rows[100][0], "title": "Test", "sector": "Handel & Zölle", "url": "https://x"}],
            "scenarios": [{"radar": "s", "analog": "e", "days": 10}]}), encoding="utf-8")
        out = ev.build(nxt, [{"slug": "s", "title": "Szenario", "p": 0.2, "end": "2027-06-30", "url": "https://p"}])
        idx = out["indices"][0]
        self.assertEqual(idx["key"], "msci_world")
        self.assertEqual(idx["last"], 120.0)
        self.assertTrue(idx["band"])
        self.assertEqual(idx["scenarios"][0]["p"], 0.2)
        self.assertIsNotNone(out["events"][0]["reactions"]["msci_world"]["r5"])
        self.assertEqual(out["patterns"]["msci_world"][0]["sector"], "Handel & Zölle")


class MilestoneTest(TempRoot):
    def setUp(self):
        super().setUp()
        rows = daily("2026-06-01", [100 + (i % 3) for i in range(140)])
        ev.write("IE00B4L5Y983", rows)
        self.rows = rows
        (self.root / "research").mkdir(parents=True, exist_ok=True)
        (self.root / "research" / "termine.md").write_text(
            "| Datum | Termin | Quelle | Status |\n|---|---|---|---|\n"
            "| 09.12.2026 | FOMC-Sitzung mit Zinsentscheid | https://x | bestätigt |\n", encoding="utf-8")

    def catalog(self, views):
        cat = {"events": [], "recurring": {"Fed-Zinsentscheid": {"dates": [self.rows[50][0]], "match": "FOMC"}},
               "reports": [{"company": "Testwerk", "short": "TW", "indices": ["msci_world"],
                            "past": [self.rows[20][0], self.rows[60][0], self.rows[90][0], self.rows[120][0]],
                            "next": "2027-01-20", "next_status": "unbestätigt", "next_source": "x"}],
               "views": views}
        (self.root / "research" / "ereignisse.json").write_text(json.dumps(cat), encoding="utf-8")
        return cat

    def test_move_counts_trading_days_and_needs_daily_closes(self):
        rows = daily("2026-03-02", [100, 102, 99, 110])              # Mon..Thu
        self.assertEqual(ev.move(rows, "2026-03-03"), round(99 / 100 - 1, 4))   # base Mon, two days on
        self.assertIsNone(ev.move(rows, "2026-03-05"))                         # window not complete yet
        coarse = [(d, v, "2-tägig") for d, v, _ in rows]
        self.assertIsNone(ev.move(coarse, "2026-03-03"))

    def test_milestones_carry_views_and_comparisons(self):
        self.catalog({"2026-12-09|Fed": {"direction": "neutral", "reason": "im Kurs", "added": "2026-12-02"}})
        day = "2026-12-01"
        out = ev.build(day)
        ms = {m["key"]: m for m in out["indices"][0]["milestones"]}
        self.assertEqual(ms["Fed"]["view"]["direction"], "neutral")
        self.assertEqual(ms["Fed"]["cmp"]["basis"], "Fed-Zinsentscheid")
        self.assertEqual(ms["TW"]["cmp"]["basis"], "eigene Berichte")
        self.assertEqual(ms["TW"]["cmp"]["n"], 4)
        self.assertIsNone(ms["TW"]["view"])
        self.assertEqual([m.split(" ")[0] for m in ev.missing_views(day)], ["2027-01-20|TW"])

    def test_views_are_measured_after_the_date(self):
        d = self.rows[100][0]                                          # value pattern 100,101,102 repeats
        self.catalog({f"{d}|TW": {"direction": "positiv", "reason": "x", "added": "2026-06-01"},
                      f"{self.rows[110][0]}|Fed": {"direction": "negativ", "reason": "y", "added": "2026-06-01"}})
        ev.write("SP500", self.rows)
        res = {r["key"]: r for r in ev.view_results(self.rows[-1][0])}
        expected = ev.move(self.rows, d)
        self.assertEqual(res["TW"]["moves"]["MSCI World"]["move"], expected)
        self.assertEqual(res["TW"]["hits"], int(expected > 0))
        fed = res["Fed"]
        self.assertEqual((fed["index"], fed["n"]), ("sp500", 1))        # counted once, on the S&P 500
        self.assertEqual(set(fed["moves"]), {"MSCI World", "S&P 500"})  # the other indices stay as detail

    def test_rule_of_thumb_from_the_past_only(self):
        d = self.rows[100][0]
        self.catalog({f"{d}|Fed": {"direction": "neutral", "reason": "x", "added": "2026-06-01"}})
        rises = [(dd, 200.0 + 10 * i, res) for i, (dd, _, res) in enumerate(daily(self.rows[-1][0], [0] * 30)[1:])]
        ev.write("SP500", self.rows + rises)                           # big moves after the date must not count
        fed = ev.view_results(rises[-1][0])[0]
        self.assertEqual(fed["base"]["basis"], "alle Handelstage")      # one past Fed date is too few to compare
        self.assertAlmostEqual(fed["base"]["positiv"], 1 / 3, places=2)  # pattern 100, 101, 102: one window in three rises
        self.assertAlmostEqual(fed["base"]["neutral"], 2 / 3, places=2)
        self.assertEqual(fed["expected"], fed["base"]["neutral"])
        sc = ev.score([fed])
        self.assertEqual((sc["n"], sc["expected"]), (1, round(fed["base"]["neutral"], 2)))
        self.assertEqual(sc["always_neutral"], int(fed["naive"]["neutral"]))

    def test_comparable_dates_set_the_rule_when_there_are_enough(self):
        d = self.rows[130][0]
        past = [self.rows[i][0] for i in range(10, 130, 12)]           # ten earlier Fed dates
        cat = self.catalog({f"{d}|Fed": {"direction": "positiv", "reason": "x", "added": "2026-06-01"}})
        cat["recurring"]["Fed-Zinsentscheid"]["dates"] = past
        (self.root / "research" / "ereignisse.json").write_text(json.dumps(cat), encoding="utf-8")
        ev.write("SP500", self.rows)
        fed = ev.view_results(self.rows[-1][0])[0]
        self.assertEqual(fed["base"]["basis"], "frühere Termine (Fed-Zinsentscheid)")
        self.assertEqual(fed["base"]["n"], 10)

    def test_view_problems(self):
        cat = self.catalog({"2026-12-09|Fed": {"direction": "hoch", "reason": ""},
                            "kein-datum|X": {"direction": "neutral", "reason": "siehe https://x"}})
        cat["reports"].append({"company": "Doppelt", "short": "TW", "indices": ["mond"], "past": ["2026-02-30"]})
        bad = " | ".join(ev.problems(cat))
        for word in ("direction", "Links", "YYYY-MM-DD|Kürzel", "doppelt", "indices", "kein Datum"):
            self.assertIn(word, bad)
