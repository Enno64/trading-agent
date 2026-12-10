"""Load and check config/limits.toml and config/universe.toml."""
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


def root() -> Path:
    """Repository root. Tests point DEPOT_ROOT at a temporary directory."""
    return Path(os.environ.get("DEPOT_ROOT") or Path(__file__).resolve().parent.parent)


def isin_is_valid(isin) -> bool:
    """ISO 6166: country code, nine characters, Luhn check digit over letters mapped to 10-35."""
    if not isinstance(isin, str) or len(isin) != 12 or not isin.isascii() or not isin.isalnum():
        return False
    if isin != isin.upper() or not isin[:2].isalpha() or not isin[-1].isdigit():
        return False
    digits = "".join(str(int(c, 36)) for c in isin[:-1])
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 == 0 else 1)
        total += d - 9 if d > 9 else d
    return (10 - total % 10) % 10 == int(isin[-1])


@dataclass(frozen=True)
class Instrument:
    isin: str
    name: str
    kind: str                     # "etf" or "stock"
    benchmark: bool = False


@dataclass(frozen=True)
class Limits:
    start_capital_eur: float
    cash_buffer: float
    max_weight_stock: float
    max_weight_etf: float
    max_new_positions_per_day: int
    max_daily_turnover: float
    max_orders_per_day: int
    min_order_eur: float
    stop_loss: float
    reduce_only_drawdown: float
    halt_drawdown: float
    limit_buffer: float
    exit_limit_buffer: float
    fee_per_order_eur: float
    spread_bps: float
    slippage_bps: float


FRACTIONS = ("cash_buffer", "max_weight_stock", "max_weight_etf", "max_daily_turnover", "stop_loss",
             "reduce_only_drawdown", "halt_drawdown", "limit_buffer", "exit_limit_buffer")


def _read(name: str) -> dict:
    with open(root() / "config" / name, "rb") as f:
        return tomllib.load(f)


def load_limits() -> Limits:
    # The sections in limits.toml only group the keys for reading; every key is unique.
    limits = Limits(**{k: v for section in _read("limits.toml").values() for k, v in section.items()})
    for name in FRACTIONS:
        if not 0 < getattr(limits, name) < 1:
            raise ValueError(f"limits.toml: {name} muss zwischen 0 und 1 liegen")
    if limits.halt_drawdown <= limits.reduce_only_drawdown:
        raise ValueError("limits.toml: halt_drawdown muss größer als reduce_only_drawdown sein")
    if limits.max_new_positions_per_day < 1 or limits.max_orders_per_day < 1:
        raise ValueError("limits.toml: max_new_positions_per_day und max_orders_per_day müssen mindestens 1 sein")
    return limits


def load_universe() -> dict[str, Instrument]:
    universe: dict[str, Instrument] = {}
    for item in _read("universe.toml")["instrument"]:
        inst = Instrument(**item)
        if not isin_is_valid(inst.isin):
            raise ValueError(f"universe.toml: ungültige ISIN {inst.isin}")
        if inst.kind not in ("etf", "stock"):
            raise ValueError(f'universe.toml: {inst.isin} braucht kind = "etf" oder "stock"')
        if inst.isin in universe:
            raise ValueError(f"universe.toml: {inst.isin} steht doppelt drin")
        universe[inst.isin] = inst
    benchmarks = [i for i in universe.values() if i.benchmark]
    if len(benchmarks) != 1 or benchmarks[0].kind != "etf":
        raise ValueError("universe.toml: genau ein ETF braucht benchmark = true")
    return universe


def benchmark_isin(universe: dict[str, Instrument]) -> str:
    return next(i.isin for i in universe.values() if i.benchmark)


def label(universe: dict[str, Instrument], isin: str) -> str:
    return universe[isin].name if isin in universe else isin
