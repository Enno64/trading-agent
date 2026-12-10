"""Where the gap to the benchmark comes from: start delay, cash buffer, costs and the decisions of Metis.

Everything is worked out from state/equity.csv, state/trades.csv and the price files in data/prices/. The parts add up
exactly to the excess return between two settled days (depot return minus benchmark return).

Day by day the depot gains, beyond what the benchmark would have earned on the same value,
X = V_d − V_{d−1} · B_d / B_{d−1}  (V depot value, B close of the benchmark ETF). X splits into
- cash held since the previous close, −cash · r_B: up to the cash buffer of the rules (config/limits.toml) it is the
  "Cash-Puffer"; above it, up to and including the day of the first fill, the "Startverzögerung", later a decision;
- single stocks held since the previous close, value · (r_stock − r_B): a decision;
- every fill: the move between the execution price before costs and the close (benchmark ETF up to the first fill
  day: Startverzögerung, otherwise a decision) and the costs, fee plus spread and slippage (the price before costs
  follows from the cost rate in config/limits.toml): "Kosten";
- what is left, rounding to cents: a decision.
Cash above the buffer after the start (a deliberate cash quota, money between a sale and the next purchase) counts as
a decision of Metis, as do single stocks. A euro gained on day d buys X / B_d benchmark units; on day t it is worth
X · B_t / B_d, divided by the depot value of the base day. That makes the parts add up to the excess return.
"""
import json
from collections import defaultdict

from . import state
from .broker import cost_rate
from .config import Limits, root

PARTS = (("start", "Startverzögerung"), ("puffer", "Cash-Puffer"), ("kosten", "Kosten"),
         ("metis", "Entscheidungen von Metis"))


def _closes(day: str, cache: dict) -> dict:
    if day not in cache:
        path = root() / "data" / "prices" / f"{day}.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            cache[day] = {isin: float(p["close"]) for isin, p in doc.get("prices", {}).items() if "close" in p}
        except (OSError, ValueError, TypeError):
            cache[day] = {}
    return cache[day]


def first_fill(trades: list[dict]) -> str | None:
    return min((t["date"] for t in trades), default=None)


def daily(limits: Limits, bench: str, rows: list[dict], trades: list[dict]) -> list[dict]:
    """The parts of X for every settled day after the first, in euros of that day."""
    c, fill, cache = cost_rate(limits), first_fill(trades), {}
    by_day = defaultdict(list)
    for t in trades:
        by_day[t["date"]].append(t)
    qty = defaultdict(int)                                    # shares held at the previous close
    out = []
    for i, r in enumerate(rows):
        day = r["date"]
        if i:
            prev = rows[i - 1]
            v0, v1 = float(prev["equity"]), float(r["equity"])
            b0, b1 = float(prev["benchmark_close"]), float(r["benchmark_close"])
            cash0, rb = float(prev["cash"]), b1 / b0 - 1
            x = v1 - v0 * (1 + rb)
            parts = dict.fromkeys(k for k, _ in PARTS)
            parts.update({k: 0.0 for k in parts})
            early = fill is None or day <= fill
            buffer = min(max(cash0, 0.0), limits.cash_buffer * v0)
            parts["puffer"] -= buffer * rb
            parts["start" if early else "metis"] -= (cash0 - buffer) * rb
            p0, p1 = _closes(prev["date"], cache), _closes(day, cache)
            for isin, q in qty.items():
                if isin != bench and q and isin in p0 and isin in p1:
                    parts["metis"] += q * p0[isin] * (p1[isin] / p0[isin] - 1 - rb)
            for t in by_day.get(day, []):
                q, price, fee = int(t["qty"]), float(t["price"]), float(t["fee"])
                close = b1 if t["isin"] == bench else p1.get(t["isin"])
                if t["side"] == "buy":
                    ref = price / (1 + c)
                    move = q * (close - ref) if close is not None else 0.0
                    parts["kosten"] += q * (ref - price) - fee
                else:
                    ref = price / (1 - c)
                    move = q * (ref - close) if close is not None else 0.0
                    parts["kosten"] += q * (price - ref) - fee
                parts["start" if t["isin"] == bench and early else "metis"] += move
            parts["metis"] += x - sum(parts.values())
            out.append({"date": day, "benchmark_close": b1, **parts})
        for t in by_day.get(day, []):
            qty[t["isin"]] += int(t["qty"]) if t["side"] == "buy" else -int(t["qty"])
    return out


def between(rows: list[dict], days: list[dict], base: str, day: str) -> dict:
    """Depot and benchmark return from the close of base to the close of day, and the parts of the gap."""
    by = {r["date"]: r for r in rows}
    vb, bb = float(by[base]["equity"]), float(by[base]["benchmark_close"])
    vt, bt = float(by[day]["equity"]), float(by[day]["benchmark_close"])
    parts = {k: sum(x[k] / x["benchmark_close"] for x in days if base < x["date"] <= day) * bt / vb for k, _ in PARTS}
    return {"from": base, "to": day, "depot": vt / vb - 1, "benchmark": bt / bb - 1, "total": vt / vb - bt / bb,
            "parts": {k: round(v, 6) for k, v in parts.items()}}


def build(limits: Limits, bench: str, day: str, rows: list[dict] | None = None,
          trades: list[dict] | None = None) -> dict | None:
    """Since the start, since full investment (from the close of the first fill day) and for day's week."""
    rows = [r for r in (rows if rows is not None else state.read_csv("equity.csv")) if r["date"] <= day]
    trades = [t for t in (trades if trades is not None else state.read_csv("trades.csv")) if t["date"] <= day]
    if not rows or rows[-1]["date"] != day:
        return None
    days = daily(limits, bench, rows, trades)
    fill = first_fill(trades)
    return {"since_start": between(rows, days, rows[0]["date"], day),
            "since_full": between(rows, days, fill, day) if fill and fill < day and fill in {r["date"] for r in rows}
            else None,
            "first_fill": fill, "days": days, "rows": rows}


def load(day: str) -> dict | None:
    """build() with the limits and the benchmark from config/."""
    from .config import benchmark_isin, load_limits, load_universe
    return build(load_limits(), benchmark_isin(load_universe()), day)


def week_lines(w: dict | None, fill: str | None) -> list[str]:
    """For the weekly review: the week's gap and its parts; says so if the start delay falls into the week."""
    if not w:
        return []
    out = [f"Abweichung vom MSCI World in dieser Woche {pp(w['total'])} Prozentpunkte: {parts_text(w)}"]
    if abs(w["parts"]["start"]) >= 0.0005 and fill:
        out.append(f"Die Woche enthält die Startverzögerung: Der Benchmark-ETF wurde erst am {fill[8:10]}.{fill[5:7]}. "
                   "gekauft. Die Leistung von Metis zeigt nur der Teil „Entscheidungen von Metis“.")
    return out


def week(z: dict, monday: str) -> dict | None:
    """The gap in the week from monday on, against the last close before it (or the start)."""
    if not z:
        return None
    rows = z["rows"]
    before = [r["date"] for r in rows if r["date"] < monday]
    base = before[-1] if before else rows[0]["date"]
    return between(rows, z["days"], base, rows[-1]["date"]) if base != rows[-1]["date"] else None


def pp(x: float) -> str:
    """Percentage points, one decimal, German style."""
    value = round(x * 100, 1) + 0.0
    return (f"{value:+.1f}" if value else "0.0").replace(".", ",")


def parts_text(b: dict) -> str:
    return " · ".join(f"{name} {pp(b['parts'][k])}" for k, name in PARTS)


def lines(z: dict | None) -> list[str]:
    """For the daily update: where the gap since the start comes from, and the gap since full investment."""
    if not z or not z["since_start"]:
        return []
    s = z["since_start"]
    out = [f"Abweichung vom Benchmark seit Start {pp(s['total'])} Prozentpunkte: {parts_text(s)}"]
    f = z.get("since_full")
    if f:
        d = f["from"]
        out.append(f"Seit voller Investition ({d[8:10]}.{d[5:7]}.): Depot {_pct(f['depot'])}, Benchmark "
                   f"{_pct(f['benchmark'])}, Abweichung {pp(f['total'])} Prozentpunkte")
    return out


def _pct(x: float) -> str:
    from .fmt import pct
    return pct(x)


def summary_fields(z: dict | None) -> dict:
    """Columns of the dashboard's summary table."""
    if not z:
        return {}
    s, f = z["since_start"], z.get("since_full")
    out = {f"excess_{k}": s["parts"][k] for k, _ in PARTS}
    out.update({"full_since": f["from"] if f else "", "full_depot_return": round(f["depot"], 6) if f else None,
                "full_benchmark_return": round(f["benchmark"], 6) if f else None,
                "full_excess_return": round(f["total"], 6) if f else None})
    return out
