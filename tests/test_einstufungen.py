import json

from depot import einstufungen as es
from tests.support import BENCH, TempRoot


class EinstufungenTest(TempRoot):
    def prices(self, day, stock, bench):
        p = self.root / "data" / "prices" / f"{day}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"date": day, "prices": {"DE000STOCK00": {"close": stock}, BENCH: {"close": bench}}}))

    def test_changes_are_recorded_and_measured(self):
        self.prices("2026-12-01", 100.0, 50.0)
        first = es.record("2026-12-01", {"DE000STOCK00": "Beobachten"}, BENCH)
        self.assertEqual([(r["alt"], r["neu"], r["close"]) for r in first], [("", "Beobachten", 100.0)])
        self.assertEqual(es.record("2026-12-01", {"DE000STOCK00": "Beobachten"}, BENCH)[0]["neu"], "Beobachten")  # rerun
        self.prices("2026-12-02", 110.0, 50.0)
        self.assertEqual(es.record("2026-12-02", {"DE000STOCK00": "Beobachten"}, BENCH), [])           # unchanged
        change = es.record("2026-12-02", {"DE000STOCK00": "Kandidat"}, BENCH)
        self.assertEqual([(r["alt"], r["neu"]) for r in change], [("Beobachten", "Kandidat")])
        self.assertEqual(len(es.read()), 2)
        for n in range(3, 70):                                                                  # 67 more trading days
            self.prices(f"2027-{1 + n // 28:02d}-{1 + n % 28:02d}", 110.0 + n, 50.0)
        s = es.summary("2027-12-31", BENCH)
        obs = s["levels"]["Beobachten"]["21"]
        self.assertEqual((obs["n"], obs["enough"]), (1, False))
        self.assertGreater(obs["mean"], 0.2)                                                    # 100 → 131 vs flat benchmark
        self.assertEqual(s["levels"]["Kandidat"]["63"]["n"], 1)
        self.assertEqual(s["levels"]["Kein Kandidat"]["21"]["n"], 0)
        text = "\n".join(es.lines(s))
        self.assertIn("2 Einstufungen seit 2026-12-01", text)
        self.assertIn("Kein Kandidat: noch nichts messbar", text)
