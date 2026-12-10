import os
import shutil
import tempfile
import unittest
from pathlib import Path

from depot.config import Instrument, Limits

REPO = Path(__file__).resolve().parent.parent

BENCH = "IE00B4L5Y983"
SAP = "DE0007164600"
SIEMENS = "DE0007236101"
ALLIANZ = "DE0008404005"
TELEKOM = "DE0005557508"

UNIVERSE = {
    BENCH: Instrument(BENCH, "MSCI World ETF", "etf", benchmark=True),
    SAP: Instrument(SAP, "SAP", "stock"),
    SIEMENS: Instrument(SIEMENS, "Siemens", "stock"),
    ALLIANZ: Instrument(ALLIANZ, "Allianz", "stock"),
    TELEKOM: Instrument(TELEKOM, "Deutsche Telekom", "stock"),
}

# Fixed here so that editing config/limits.toml does not change what the unit tests expect.
LIMITS = Limits(start_capital_eur=10_000.0, cash_buffer=0.02, max_weight_stock=0.10, max_weight_etf=0.30,
                max_new_positions_per_day=3, max_daily_turnover=0.20, max_orders_per_day=10,
                min_order_eur=100.0, stop_loss=0.08, reduce_only_drawdown=0.10, halt_drawdown=0.15,
                limit_buffer=0.005, exit_limit_buffer=0.03, fee_per_order_eur=1.0, spread_bps=10,
                slippage_bps=5)


class TempRoot(unittest.TestCase):
    """Runs a test against a copy of config/ in a temporary DEPOT_ROOT."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(REPO / "config", self.root / "config")
        os.environ["DEPOT_ROOT"] = str(self.root)

    def tearDown(self):
        os.environ.pop("DEPOT_ROOT", None)
        self._tmp.cleanup()
