import json

from depot import zerlegung as z
from tests.support import BENCH, LIMITS, SAP, TempRoot


def row(day, equity, cash, bench):
    return {"date": day, "equity": str(equity), "cash": str(cash), "benchmark_close": str(bench), "drawdown": "0"}


class GapTest(TempRoot):
    def prices(self, day, closes):
        path = self.root / "data" / "prices" / f"{day}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"date": day, "prices": {k: {"close": v} for k, v in closes.items()}}))

    def test_start_delay_costs_and_buffer_add_up(self):
        c = (LIMITS.spread_bps / 2 + LIMITS.slippage_bps) / 10_000
        fill = round(103.0 * (1 + c), 4)                       # bought at the open of the third day, plus costs
        qty = 95
        cash = round(10_000 - qty * fill - 1.0, 2)
        rows = [row("2026-11-26", 10_000, 10_000, 100.0), row("2026-11-27", 10_000, 10_000, 102.0),
                row("2026-11-30", round(cash + qty * 104.0, 2), cash, 104.0),
                row("2026-12-01", round(cash + qty * 101.0, 2), cash, 101.0)]
        trades = [{"date": "2026-11-30", "side": "buy", "isin": BENCH, "qty": str(qty), "price": str(fill), "fee": "1.0"}]
        r = z.build(LIMITS, BENCH, "2026-12-01", rows, trades)
        s = r["since_start"]
        self.assertAlmostEqual(sum(s["parts"].values()), s["total"], places=5)
        self.assertLess(s["parts"]["start"], -0.02)               # in cash while the benchmark rose 3 % before the fill
        self.assertAlmostEqual(s["parts"]["kosten"], -(qty * fill * c / (1 + c) + 1.0) / 10_000 * 101.0 / 104.0, places=5)
        self.assertLess(s["parts"]["puffer"], 0)
        self.assertAlmostEqual(s["parts"]["metis"], s["total"] - s["parts"]["start"] - s["parts"]["puffer"]
                               - s["parts"]["kosten"], places=5)
        self.assertEqual(r["first_fill"], "2026-11-30")
        f = r["since_full"]
        self.assertEqual(f["from"], "2026-11-30")
        self.assertAlmostEqual(f["total"], f["depot"] - f["benchmark"], places=9)
        self.assertEqual(f["parts"]["start"], 0)                   # after full investment there is no start delay
        text = "\n".join(z.lines(r))
        self.assertIn("Abweichung vom Benchmark seit Start", text)
        self.assertIn("Seit voller Investition (30.11.)", text)
        w = z.week(r, "2026-11-30")
        self.assertEqual(w["from"], "2026-11-27")
        self.assertIn("enthält die Startverzögerung", " ".join(z.week_lines(w, r["first_fill"])))

    def test_single_stock_is_a_decision(self):
        rows = [row("2026-12-01", 10_000, 200, 100.0), row("2026-12-02", 10_000 + 1_000 * 0.10 + 8_800 * 0.0 - 200 * 0.0, 200, 100.0)]
        trades = [{"date": "2026-11-30", "side": "buy", "isin": BENCH, "qty": "88", "price": "100", "fee": "1.0"},
                  {"date": "2026-11-30", "side": "buy", "isin": SAP, "qty": "20", "price": "50", "fee": "1.0"}]
        self.prices("2026-12-01", {BENCH: 100.0, SAP: 50.0})
        self.prices("2026-12-02", {BENCH: 100.0, SAP: 55.0})
        r = z.build(LIMITS, BENCH, "2026-12-02", rows, trades)
        s = r["since_start"]
        self.assertAlmostEqual(s["parts"]["metis"], 0.01, places=6)   # SAP +10 % on 1.000 € while the benchmark stood still
        self.assertEqual(s["parts"]["start"], 0)
        self.assertAlmostEqual(sum(s["parts"].values()), s["total"], places=6)
