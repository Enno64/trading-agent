import unittest

from depot.broker import cost_rate, fill_price, settle_orders
from depot.prices import Bar
from depot.state import Order, Portfolio, Position
from tests.support import BENCH, LIMITS, SAP

C = cost_rate(LIMITS)                         # 10 bps: half of 10 bps spread plus 5 bps slippage


class FillPriceTest(unittest.TestCase):
    bar = Bar(close=100.0, open=101.0, high=102.0, low=98.0)

    def test_buy_at_open_plus_costs(self):
        self.assertAlmostEqual(fill_price(Order("buy", SAP, 1, 102.0, ""), self.bar, LIMITS), 101 * (1 + C))

    def test_buy_at_limit_when_the_low_reaches_it(self):
        self.assertEqual(fill_price(Order("buy", SAP, 1, 99.0, ""), self.bar, LIMITS), 99.0)

    def test_buy_not_filled_when_the_low_stays_above_the_limit(self):
        self.assertIsNone(fill_price(Order("buy", SAP, 1, 97.0, ""), self.bar, LIMITS))

    def test_sell_at_open_minus_costs(self):
        self.assertAlmostEqual(fill_price(Order("sell", SAP, 1, 99.0, ""), self.bar, LIMITS), 101 * (1 - C))

    def test_sell_at_limit_when_the_high_reaches_it(self):
        self.assertEqual(fill_price(Order("sell", SAP, 1, 101.5, ""), self.bar, LIMITS), 101.5)

    def test_close_only(self):
        self.assertAlmostEqual(fill_price(Order("buy", SAP, 1, 101.0, ""), Bar(close=100.0), LIMITS), 100 * (1 + C))
        self.assertIsNone(fill_price(Order("buy", SAP, 1, 99.0, ""), Bar(close=100.0), LIMITS))


class SettleTest(unittest.TestCase):
    def test_sells_fund_buys_and_costs_are_booked(self):
        pf = Portfolio(cash=0.0, start_capital=1000.0, peak_equity=1000.0,
                       positions={BENCH: Position(qty=10, avg_cost=100.0)},
                       pending=[Order("buy", SAP, 4, 300.0, "These"), Order("sell", BENCH, 10, 90.0, "Benchmark-ETF")])
        events = settle_orders(pf, {BENCH: Bar(close=100.0), SAP: Bar(close=200.0)}, LIMITS)
        # Sell first: 10 × 99.9 − 1 € fee = 998 €. Then buy 4 × 200.2 + 1 € fee.
        self.assertNotIn(BENCH, pf.positions)
        self.assertEqual(pf.positions[SAP].qty, 4)
        self.assertAlmostEqual(pf.positions[SAP].avg_cost, (4 * 200.2 + 1) / 4, places=4)
        self.assertAlmostEqual(pf.cash, 998.0 - 4 * 200.2 - 1, places=2)
        self.assertEqual([e["status"] for e in events], ["ausgeführt", "ausgeführt"])
        self.assertEqual(pf.pending, [])

    def test_buy_is_cut_to_the_cash_on_hand(self):
        pf = Portfolio(cash=500.0, start_capital=500.0, peak_equity=500.0, pending=[Order("buy", SAP, 10, 300.0, "x")])
        events = settle_orders(pf, {SAP: Bar(close=200.0)}, LIMITS)
        self.assertEqual(pf.positions[SAP].qty, 2)
        self.assertIn("nur 2 von 10", events[0]["note"])

    def test_unreached_limit_expires(self):
        pf = Portfolio(cash=500.0, start_capital=500.0, peak_equity=500.0, pending=[Order("buy", SAP, 1, 150.0, "x")])
        events = settle_orders(pf, {SAP: Bar(close=200.0)}, LIMITS)
        self.assertEqual(events[0]["status"], "verfallen")
        self.assertEqual(pf.cash, 500.0)
        self.assertEqual(pf.positions, {})


if __name__ == "__main__":
    unittest.main()
