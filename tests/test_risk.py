import unittest
from dataclasses import replace

from depot.prices import Bar
from depot.risk import plan
from depot.state import Portfolio, Position
from tests.support import ALLIANZ, BENCH, LIMITS, SAP, SIEMENS, TELEKOM, UNIVERSE


def depot(cash=10_000.0, positions=None, peak=10_000.0):
    return Portfolio(cash=cash, start_capital=10_000.0, peak_equity=peak, positions=positions or {})


def run(pf, closes, targets, limits=LIMITS):
    bars = {isin: Bar(close=c) for isin, c in closes.items()}
    return plan(pf, bars, {"targets": targets}, limits, UNIVERSE, BENCH)


def target(isin, weight):
    return {"isin": isin, "weight": weight, "thesis": "These", "exit": "Ausstieg"}


class RiskGateTest(unittest.TestCase):
    def test_first_day_puts_everything_but_the_buffer_into_the_benchmark(self):
        orders, notes = run(depot(), {BENCH: 100.0}, [])
        # The benchmark gets the wide limit (3 %), so the cash check leaves one share less.
        self.assertEqual([(o.side, o.isin, o.qty, o.limit) for o in orders], [("buy", BENCH, 97, 103.0)])
        self.assertEqual(notes, [])

    def test_stock_buys_keep_the_narrow_limit(self):
        pf = depot(cash=200.0, positions={BENCH: Position(98, 100.0)})
        orders, _ = run(pf, {BENCH: 100.0, SAP: 50.0}, [target(SAP, 0.05)])
        sap = [o for o in orders if o.isin == SAP]
        self.assertEqual(len(sap), 1)
        self.assertEqual(sap[0].limit, 50.25)

    def test_new_stock_is_funded_from_the_benchmark(self):
        pf = depot(cash=200.0, positions={BENCH: Position(98, 100.0)})
        orders, _ = run(pf, {BENCH: 100.0, SAP: 50.0}, [target(SAP, 0.05)])
        self.assertEqual([(o.side, o.isin, o.qty) for o in orders], [("sell", BENCH, 5), ("buy", SAP, 10)])

    def test_weight_above_the_cap_is_cut(self):
        orders, notes = run(depot(), {BENCH: 100.0, SAP: 50.0}, [target(SAP, 0.30)])
        self.assertEqual(next(o.qty for o in orders if o.isin == SAP), 20)   # 10 % of 10,000 € at 50 €
        self.assertTrue(any("begrenzt" in n for n in notes))

    def test_missing_thesis_and_unknown_isin_are_ignored(self):
        orders, notes = run(depot(), {BENCH: 100.0, SAP: 50.0},
                            [{"isin": SAP, "weight": 0.05}, target("US0378331005", 0.05)])
        self.assertEqual([o.isin for o in orders], [BENCH])
        self.assertEqual(len(notes), 2)

    def test_unmentioned_and_null_positions_stay_as_they_are(self):
        pf = depot(cash=200.0, positions={BENCH: Position(88, 100.0), SAP: Position(20, 45.0)})
        orders, _ = run(pf, {BENCH: 101.0, SAP: 55.0}, [target(SAP, None)])
        self.assertEqual(orders, [])

    def test_stop_loss_sells_everything_with_a_wider_limit(self):
        pf = depot(cash=200.0, positions={BENCH: Position(88, 100.0), SAP: Position(20, 50.0)})
        orders, _ = run(pf, {BENCH: 100.0, SAP: 45.0}, [target(SAP, None)])
        sap = next(o for o in orders if o.isin == SAP)
        self.assertEqual((sap.side, sap.qty, sap.limit), ("sell", 20, round(45.0 * 0.97, 2)))
        self.assertIn("Stop-Loss", sap.reason)
        self.assertEqual(orders[0].isin, SAP)                               # forced exits go first

    def test_drawdown_allows_only_sells(self):
        pf = depot(cash=1_000.0, positions={BENCH: Position(90, 100.0)}, peak=11_500.0)
        orders, notes = run(pf, {BENCH: 100.0, SAP: 50.0}, [target(SAP, 0.05)])
        self.assertTrue(all(o.side == "sell" for o in orders))
        self.assertTrue(any("nur Verkäufe" in n for n in notes))

    def test_halted_depot_gets_no_orders(self):
        pf = depot()
        pf.halted = True
        orders, notes = run(pf, {BENCH: 100.0}, [])
        self.assertEqual(orders, [])
        self.assertIn("gestoppt", notes[0])

    def test_at_most_three_new_positions_a_day(self):
        targets = [target(SAP, 0.04), target(SIEMENS, 0.05), target(ALLIANZ, 0.03), target(TELEKOM, 0.02)]
        orders, notes = run(depot(), {BENCH: 100.0, SAP: 50.0, SIEMENS: 50.0, ALLIANZ: 50.0, TELEKOM: 50.0}, targets)
        self.assertEqual({o.isin for o in orders if o.isin != BENCH}, {SIEMENS, SAP, ALLIANZ})
        self.assertTrue(any("neue Positionen" in n for n in notes))

    def test_daily_turnover_limit(self):
        limits = replace(LIMITS, max_daily_turnover=0.15)
        orders, notes = run(depot(), {BENCH: 100.0, SAP: 50.0, SIEMENS: 50.0},
                            [target(SAP, 0.10), target(SIEMENS, 0.08)], limits)
        self.assertEqual({o.isin for o in orders if o.isin != BENCH}, {SAP})
        self.assertTrue(any("Tagesumschlag" in n for n in notes))

    def test_benchmark_is_not_sold_for_buys_that_fall_away(self):
        # Fully invested: SAP and Siemens would be paid for by selling the benchmark.
        # Siemens falls to the turnover limit, so the benchmark sells only what SAP needs.
        limits = replace(LIMITS, max_daily_turnover=0.15)
        pf = depot(cash=200.0, positions={BENCH: Position(98, 100.0)})
        orders, notes = run(pf, {BENCH: 100.0, SAP: 50.0, SIEMENS: 50.0},
                            [target(SAP, 0.10), target(SIEMENS, 0.08)], limits)
        self.assertEqual([(o.side, o.isin, o.qty) for o in orders], [("sell", BENCH, 10), ("buy", SAP, 20)])
        self.assertTrue(any("Benchmark-Verkauf um 8 Stück verringert" in n for n in notes))

    def test_benchmark_sell_disappears_when_all_buys_fall_away(self):
        limits = replace(LIMITS, max_daily_turnover=0.05)
        pf = depot(cash=200.0, positions={BENCH: Position(98, 100.0)})
        orders, notes = run(pf, {BENCH: 100.0, SAP: 50.0}, [target(SAP, 0.08)], limits)
        self.assertEqual(orders, [])
        self.assertTrue(any("Benchmark-Verkauf entfällt" in n for n in notes))

    def test_deliberate_benchmark_weight_is_not_touched(self):
        limits = replace(LIMITS, max_daily_turnover=0.05)
        pf = depot(cash=200.0, positions={BENCH: Position(98, 100.0)})
        orders, _ = run(pf, {BENCH: 100.0, SAP: 50.0},
                        [target(SAP, 0.08), {"isin": BENCH, "weight": 0.5}], limits)
        self.assertEqual([(o.side, o.isin, o.qty) for o in orders], [("sell", BENCH, 48)])


if __name__ == "__main__":
    unittest.main()
