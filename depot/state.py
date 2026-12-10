"""Depot state under state/: portfolio.json, equity.csv and trades.csv."""
import csv
import json
from dataclasses import asdict, dataclass, field

from .config import root


@dataclass
class Position:
    qty: int
    avg_cost: float                                        # EUR per share, fees included


@dataclass
class Order:
    side: str                                              # "buy" or "sell"
    isin: str
    qty: int
    limit: float
    reason: str


@dataclass
class Portfolio:
    cash: float
    start_capital: float
    peak_equity: float
    positions: dict[str, Position] = field(default_factory=dict)
    pending: list[Order] = field(default_factory=list)     # day orders for the next trading day
    plan_notes: list[str] = field(default_factory=list)    # what the risk gate changed or refused
    events: list[dict] = field(default_factory=list)       # fills and expiries of the last settle
    warnings: list[str] = field(default_factory=list)      # price checks and stops of the last settle
    halted: bool = False
    start_date: str | None = None
    benchmark_start: float | None = None
    last_settled: str | None = None

    def equity(self, closes: dict[str, float]) -> float:
        return self.cash + sum(pos.qty * closes[isin] for isin, pos in self.positions.items())


def _file(name: str):
    return root() / "state" / name


def load(start_capital: float) -> Portfolio:
    path = _file("portfolio.json")
    if not path.exists():
        return Portfolio(cash=start_capital, start_capital=start_capital, peak_equity=start_capital)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["positions"] = {isin: Position(**p) for isin, p in data["positions"].items()}
    data["pending"] = [Order(**o) for o in data["pending"]]
    return Portfolio(**data)


def save(pf: Portfolio) -> None:
    path = _file("portfolio.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(pf), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def append_csv(name: str, row: dict) -> None:
    path = _file(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(row))
        if is_new:
            writer.writeheader()
        writer.writerow(row)


def read_csv(name: str) -> list[dict]:
    path = _file(name)
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))
