"""Schattendepot der Einstufungen: do Metis's stages tell anything about the following weeks?

Metis rarely leaves the benchmark, so the analyses would never be measured. Here they are, without buying anything:
every day the code reads each stock's stage from research/watchlist.md ("Kandidat", "Beobachten", "Kein Kandidat")
and writes each change to data/einstufungen.csv, with the stock's and the benchmark ETF's close of that day; the first
run writes the current stages as the start. A row is an entry into a stage. After 21 and 63 trading days the code
measures the stock against the benchmark (only prices from data/prices) and sums up per stage. It should come out
Kandidat > Beobachten > Kein Kandidat; a group counts from MIN_N entries on, like the Lern-Schleife.
"""
import csv
import json

from .config import benchmark_isin, load_universe, root
from .lernen import MIN_N
from .scouting import watchlist_levels

LEVELS = ("Kandidat", "Beobachten", "Kein Kandidat")
HORIZONS = (21, 63)
FIELDS = ["date", "isin", "alt", "neu", "close", "bench_close"]


def path():
    return root() / "data" / "einstufungen.csv"


def read() -> list[dict]:
    p = path()
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _closes(day: str) -> dict[str, float]:
    p = root() / "data" / "prices" / f"{day}.json"
    if not p.exists():
        return {}
    try:
        prices = json.loads(p.read_text(encoding="utf-8")).get("prices") or {}
    except json.JSONDecodeError:
        return {}
    return {i: float(v["close"]) for i, v in prices.items() if isinstance(v, dict) and v.get("close") is not None}


def _days() -> list[str]:
    return sorted(p.stem for p in (root() / "data" / "prices").glob("*.json"))


def record(day: str, levels: dict[str, str] | None = None, bench: str | None = None) -> list[dict]:
    """Write today's changes of stage (on the first run: every stage as the start) and return them."""
    levels = watchlist_levels() if levels is None else levels
    bench = bench or benchmark_isin(load_universe())
    rows = read()
    last: dict[str, str] = {}
    for r in rows:
        if r["date"] < day:
            last[r["isin"]] = r["neu"]
    rows = [r for r in rows if r["date"] != day]                # a repeated run of the day replaces its rows
    closes = _closes(day)
    new = []
    for isin, level in sorted(levels.items()):
        if last.get(isin) == level:
            continue
        new.append({"date": day, "isin": isin, "alt": last.get(isin, ""), "neu": level,
                    "close": closes.get(isin, ""), "bench_close": closes.get(bench, "")})
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows + new)
    return new


def summary(day: str, bench: str | None = None) -> dict:
    """Per stage and horizon: entries measured, mean lead over the benchmark, share ahead of it."""
    bench = bench or benchmark_isin(load_universe())
    days = [d for d in _days() if d <= day]
    cache: dict[str, dict[str, float]] = {}

    def close(d: str) -> dict[str, float]:
        if d not in cache:
            cache[d] = _closes(d)
        return cache[d]

    out = {"levels": {lv: {} for lv in LEVELS}, "entries": 0, "since": None}
    rows = read()
    out["entries"] = len(rows)
    out["since"] = rows[0]["date"] if rows else None
    for h in HORIZONS:
        groups: dict[str, list[float]] = {lv: [] for lv in LEVELS}
        for r in rows:
            if r["neu"] not in groups or not r["close"] or not r["bench_close"]:
                continue
            later = [d for d in days if d > r["date"]]
            if len(later) < h:
                continue
            d = later[h - 1]
            c, b = close(d).get(r["isin"]), close(d).get(bench)
            if c is None or b is None:
                continue
            groups[r["neu"]].append((c / float(r["close"])) / (b / float(r["bench_close"])) - 1)
        for lv, xs in groups.items():
            out["levels"][lv][str(h)] = {"n": len(xs), "mean": round(sum(xs) / len(xs), 5) if xs else None,
                                         "ahead": round(sum(1 for x in xs if x > 0) / len(xs), 3) if xs else None,
                                         "enough": len(xs) >= MIN_N}
    return out


def _pct(x: float) -> str:
    return f"{x * 100:+.1f} %".replace(".", ",").replace("-", "−")


def lines(s: dict) -> list[str]:
    if not s["entries"]:
        return ["Schattendepot der Einstufungen: noch keine Einstufung erfasst."]
    out = [f"Schattendepot der Einstufungen (nur messen, nichts wird gekauft): {s['entries']} Einstufungen seit {s['since']}; "
           f"gemessen gegen den Benchmark nach {' und '.join(str(h) for h in HORIZONS)} Handelstagen, "
           f"belastbar ab {MIN_N} je Stufe."]
    for lv in LEVELS:
        parts = []
        for h in HORIZONS:
            g = s["levels"][lv][str(h)]
            if g["n"]:
                parts.append(f"nach {h} Tagen {_pct(g['mean'])} im Schnitt, {round(g['ahead'] * 100)} % vorn (n={g['n']}"
                             + ("" if g["enough"] else ", noch zu wenige") + ")")
        out.append(f"{lv}: " + ("; ".join(parts) if parts else "noch nichts messbar"))
    return out
