import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from depot import state
from depot.__main__ import main
from tests.support import BENCH, SAP, TempRoot


class FlowTest(TempRoot):
    """Two trading days through the command line, in a temporary copy of the repository."""

    def write(self, rel, data):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            main(list(args))
        return out.getvalue()

    def prices(self, day, bars):
        self.write(f"data/prices/{day}.json", {"date": day, "source": "Test", "prices": bars})

    def decision(self, day, sap_weight):
        self.write(f"decisions/{day}.json", {
            "date": day, "summary": "Test", "tldr": ["Alles ruhig, Depot im Benchmark."],
            "watch": ["Termin"], "notes": [],
            "targets": [{"isin": SAP, "weight": sap_weight, "thesis": "Test-These", "exit": "Test-Ausstieg"}]})

    def test_two_trading_days(self):
        self.prices("2026-11-26", {BENCH: {"close": 100.0}, SAP: {"close": 50.0}})
        self.cli("settle", "2026-11-26")
        self.decision("2026-11-26", 0.05)
        self.cli("plan", "2026-11-26")
        first = self.cli("report", "2026-11-26")
        self.assertTrue(first.startswith("# Metis · Tagesupdate Do 26.11.2026"))
        self.assertIn("## Orders für den nächsten Handelstag", first)
        self.assertLess(first.index("**Kurz gesagt**"), first.index("\nDepot "))   # summary comes before the numbers
        self.assertIn("- Alles ruhig, Depot im Benchmark.", first)
        self.assertTrue((self.root / "reports" / "2026-11-26.md").exists())
        html = (self.root / "reports" / "2026-11-26.html").read_text(encoding="utf-8")
        self.assertIn("Kurz gesagt", html)
        self.assertIn('src="cid:metis-logo"', html)
        self.assertIn("Alles ruhig, Depot im Benchmark.", html)
        self.assertIn("Orders für den nächsten Handelstag", html)
        spoken = (self.root / "reports" / "2026-11-26-audio.txt").read_text(encoding="utf-8")
        self.assertTrue(spoken.startswith("Guten Morgen. Hier ist Metis"))
        self.assertIn("Kurz gesagt. Alles ruhig, Depot im Benchmark.", spoken)
        self.assertIn("Für den nächsten Handelstag geplant: Kauf von", spoken)
        self.assertNotIn("€", spoken)

        self.prices("2026-11-27", {BENCH: {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5},
                                   SAP: {"open": 50.0, "high": 51.0, "low": 49.5, "close": 50.5}})
        self.cli("settle", "2026-11-27")
        pf = state.load(10_000.0)
        self.assertGreater(pf.positions[BENCH].qty, 0)
        self.assertGreater(pf.positions[SAP].qty, 0)
        self.assertEqual(len(state.read_csv("trades.csv")), 2)
        self.assertEqual(len(state.read_csv("equity.csv")), 2)
        self.decision("2026-11-27", None)
        self.cli("plan", "2026-11-27")
        second = self.cli("report", "2026-11-27")
        self.assertIn("Abweichung vom Benchmark seit Start", second)   # the gap and where it comes from
        self.assertIn("## Betrieb diese Woche", second)        # 2026-11-27 is a Friday
        self.assertIn("Alle Tagesläufe der Woche vorhanden", second)
        self.assertIn("KAUF", second)
        self.assertIn("These: Test-These", second)
        self.assertIn("Zuletzt abgerechnet: 2026-11-27", self.cli("status"))

        out = self.root / "export"
        self.cli("export", str(out))
        summary = (out / "summary.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(summary), 2)
        self.assertIn("2026-11-27", summary[1])
        self.assertEqual(len((out / "equity.csv").read_text(encoding="utf-8").splitlines()), 3)
        self.assertEqual(len((out / "trades.csv").read_text(encoding="utf-8").splitlines()), 3)
        self.assertIn("Test-These", (out / "positions.csv").read_text(encoding="utf-8"))
        self.assertIn("Noch keine Watchlist", (out / "watchlist.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((out / "medien.json").read_text(encoding="utf-8"))["feeds"], [])
        journal = json.loads((out / "journal.json").read_text(encoding="utf-8"))
        self.assertEqual([j["date"] for j in journal], ["2026-11-27", "2026-11-26"])
        self.assertEqual(json.loads((out / "macro.json").read_text(encoding="utf-8")), [])

    def test_friday_report_shows_macro_compass_and_radar(self):
        self.prices("2026-11-27", {BENCH: {"close": 100.0}})                 # a Friday
        self.cli("settle", "2026-11-27")
        self.decision("2026-11-27", None)
        self.cli("plan", "2026-11-27")
        self.write("data/macro/2026-11-27.json", {
            "date": "2026-11-27", "phase": "Aufschwung bei sinkender Inflation", "growth": "steigt",
            "inflation": "fällt", "light": "gelb", "light_reasons": ["VIX 24.0"], "missing": [], "stale": [],
            "temperature": 41, "temperature_1m": 30, "temperature_zone": "gelb", "temperature_trend": "schlechter",
            "groups": [{"group": "Stress", "score": 41, "score_1m": 30, "zone": "gelb", "trend": "schlechter"}],
            "history": [{"date": "2026-10-28", "temperature": 30, "Stress": 30},
                        {"date": "2026-11-27", "temperature": 41, "Stress": 41}],
            "indicators": [{"id": "VIXCLS", "name": "Volatilitätsindex VIX", "group": "Stress", "unit": "Punkte",
                            "basis": "Stand", "date": "2026-11-26", "value": 24.0, "stale": False,
                            "change_1m": 3.0, "change_3m": 5.5, "score": 41, "score_1m": 30, "zone": "gelb",
                            "trend": "schlechter"}]})
        self.write("data/polymarket/2026-11-27.json", {"date": "2026-11-27", "markets": [], "movers": [
            {"question": "Fed cut in December?", "outcome": "Yes", "now": 0.6, "then": 0.35, "since": "2026-11-20",
             "volume": 2500000, "url": "https://polymarket.com/event/x"}]})
        self.write("research/signale.json", {"entries": [
            {"id": "g1", "added": "2026-11-20", "claim": "Übernahme von X", "source": "Agentur",
             "source_type": "Nachrichtenagentur", "probability": 0.3, "check_by": "2026-11-27", "outcome": None}]})
        text = self.cli("report", "2026-11-27")
        self.assertIn("## Makro-Kompass der Woche (nur beobachten)", text)
        self.assertIn("Ampel: gelb – VIX 24.0", text)
        self.assertIn("Volatilitätsindex VIX: 24,00 (Stand 2026-11-26, 3 Monate +5,50) – gelb, Tendenz schlechter", text)
        self.assertIn("Makro-Temperatur: 41 von 100 (gelb; vor 1 Monat 30, schlechter) – Stress 41", text)
        self.assertIn("## Signal-Radar (nur beobachten)", text)
        self.assertIn("Fed cut in December? – Yes 35,0 % → 60,0 % seit 2026-11-20 (Volumen 2.500.000 $)", text)
        self.assertIn("Gerücht fällig: Übernahme von X", text)
        html = (self.root / "reports" / "2026-11-27.html").read_text(encoding="utf-8")
        self.assertIn("Makro-Kompass der Woche", html)
        self.assertIn("Signal-Radar", html)
        self.assertIn("▲ 41", html)
        out = self.root / "export"
        self.cli("export", str(out))
        rows = json.loads((out / "macro.json").read_text(encoding="utf-8"))
        self.assertEqual((rows[0]["temperature"], rows[0]["group_score"], rows[0]["zone"]), (41, 41, "gelb"))
        self.assertEqual(len((out / "macro_history.csv").read_text(encoding="utf-8").splitlines()), 3)

    def test_friday_review_mnemosyne(self):
        self.prices("2026-11-26", {BENCH: {"close": 100.0}})
        self.cli("settle", "2026-11-26")
        self.decision("2026-11-26", None)
        self.cli("plan", "2026-11-26")
        self.prices("2026-11-27", {BENCH: {"close": 102.0}})               # Friday
        self.cli("settle", "2026-11-27")
        self.write("decisions/2026-11-27.json", {
            "date": "2026-11-27", "tldr": ["Woche ruhig."], "summary": "Ruhige Woche.", "targets": [],
            "review": {"confirmed": ["These A hat sich bestätigt."], "refuted": [], "open": ["These B offen."],
                       "macro": "Die Inflation bleibt hoch, das bremst Zinssenkungen.",
                       "council": ["Marks: Bewertungen hoch."], "conclusion": "Weiter im Benchmark bleiben."}})
        self.write("research/signale.json", {"entries": [
            {"id": "g1", "added": "2026-11-20", "claim": "X", "source": "Y", "source_type": "Analyst",
             "probability": 0.8, "check_by": "2026-11-27", "outcome": True, "resolved_on": "2026-11-27"}]})
        self.cli("plan", "2026-11-27")
        (self.root / "projekt.toml").write_text('dashboard = "https://example.org/dash"\nrepo = "https://example.org/repo"\n',
                                                 encoding="utf-8")
        text = self.cli("report", "2026-11-27")
        self.assertIn("## Mnemosyne · Wochenrückblick", text)
        self.assertIn("Woche: Depot ", text)
        self.assertIn("(seit Start) | 1 Trade\n", text)
        self.assertIn("eigene Mail „Mnemosyne · Wochenrückblick KW 48“", text)
        self.assertNotIn("These A", text)                                  # the daily update only points to it
        self.assertLess(text.index("## Einschätzung"), text.index("## Mnemosyne"))
        html = (self.root / "reports" / "2026-11-27.html").read_text(encoding="utf-8")
        self.assertIn("Mnemosyne · Wochenrückblick", html)
        self.assertIn("https://example.org/repo/blob/main/reports/2026-11-27-mnemosyne.md", html)
        self.assertIn('href="https://example.org/dash"', html)

        review = (self.root / "reports" / "2026-11-27-mnemosyne.md").read_text(encoding="utf-8")
        self.assertTrue(review.startswith("# Mnemosyne · Wochenrückblick KW 48 (23.11.–27.11.2026)\n"))
        self.assertIn("(seit Start) | 1 Trade\n", review)
        self.assertIn("## Bestätigt\n- These A hat sich bestätigt.", review)
        self.assertIn("## Nicht bestätigt\n- –", review)                  # all three columns, also when empty
        self.assertIn("**Daraus folgt:** Weiter im Benchmark bleiben.", review)
        self.assertIn("- Die Inflation bleibt hoch", review)
        self.assertIn("1 diese Woche aufgelöst, davon 1 eingetroffen; 0 offen; Treffsicherheit gesamt (Brier, 0 = perfekt) 0,04",
                      review)
        self.assertLess(review.index("## Makro"), review.index("## Council"))
        self.assertIn("## Nächste Woche", review)
        self.assertIn("## Hyperion · Trend-Scouting (nur beobachten)", review)
        mail = (self.root / "reports" / "2026-11-27-mnemosyne.html").read_text(encoding="utf-8")
        self.assertIn("<title>Mnemosyne · Wochenrückblick KW 48 (23.11.–27.11.2026)</title>", mail)
        self.assertIn('src="cid:mnemosyne-logo"', mail)
        self.assertNotIn("cid:hyperion-logo", mail)                      # only once assets/hyperion-96.png exists
        self.assertIn("✓ Bestätigt", mail)
        self.assertIn("MSCI World", mail)

        out = self.root / "export"
        self.cli("export", str(out))
        journal = json.loads((out / "journal.json").read_text(encoding="utf-8"))
        self.assertIn("Daraus folgt: Weiter im Benchmark bleiben.", journal[0]["review"])
        m = json.loads((out / "mnemosyne.json").read_text(encoding="utf-8"))
        self.assertEqual((m["latest"]["kw"], m["latest"]["conclusion"]), (48, "Weiter im Benchmark bleiben."))
        self.assertEqual(m["latest"]["parts"][0], {"label": "Bestätigt", "items": ["These A hat sich bestätigt."]})
        self.assertEqual(m["archive"], [])
        self.assertEqual([(w["kw"], w["trades"]) for w in m["weeks"]], [(48, 1)])
        self.assertAlmostEqual(m["weeks"][0]["benchmark"], 0.02)
        self.assertEqual((m["weeks"][0]["resolved_total"], m["weeks"][0]["views_rate"]), (1, None))
        b = json.loads((out / "beobachtung.json").read_text(encoding="utf-8"))
        self.assertEqual((b["date"], b["assets"]), ("2026-11-27", []))                 # nothing observed yet
        self.assertIn("Gold: keine Kurse", b["missing"])

    def test_weekday_report_leaves_out_the_compass(self):
        self.prices("2026-11-26", {BENCH: {"close": 100.0}})                 # a Thursday
        self.cli("settle", "2026-11-26")
        self.decision("2026-11-26", None)
        self.cli("plan", "2026-11-26")
        self.write("data/macro/2026-11-26.json", {"date": "2026-11-26", "phase": "x", "growth": "x",
                                                  "inflation": "x", "light": "grün", "indicators": []})
        text = self.cli("report", "2026-11-26")
        self.assertNotIn("Makro-Kompass", text)
        self.assertNotIn("Signal-Radar", text)
        self.assertNotIn("Mnemosyne", text)

    def test_export_needs_a_settled_day(self):
        with self.assertRaises(SystemExit):
            self.cli("export", str(self.root / "export"))

    def test_html_report_escapes_text_from_the_decision(self):
        self.prices("2026-11-26", {BENCH: {"close": 100.0}})
        self.cli("settle", "2026-11-26")
        self.write("decisions/2026-11-26.json", {"date": "2026-11-26", "tldr": ["<script>x</script>"],
                                                 "summary": "a & b", "targets": []})
        self.cli("plan", "2026-11-26")
        self.cli("report", "2026-11-26")
        html = (self.root / "reports" / "2026-11-26.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", html)
        self.assertIn("a &amp; b", html)

    def test_order_of_steps_is_enforced(self):
        self.prices("2026-11-26", {BENCH: {"close": 100.0}})
        self.decision("2026-11-26", 0.0)
        with self.assertRaises(SystemExit):
            self.cli("plan", "2026-11-26")                    # not settled yet
        self.cli("settle", "2026-11-26")
        with self.assertRaises(SystemExit):
            self.cli("settle", "2026-11-26")                  # settled twice

    def test_bad_price_file_stops_the_day(self):
        self.prices("2026-11-26", {BENCH: {"close": 100.0, "low": 101.0}})
        with self.assertRaises(SystemExit):
            self.cli("settle", "2026-11-26")
        self.assertFalse((self.root / "state" / "portfolio.json").exists())


if __name__ == "__main__":
    unittest.main()
