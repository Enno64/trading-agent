"""Daily prices in data/prices/YYYY-MM-DD.json, checked before anything uses them."""
import json
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import Instrument, root

JUMP_WARNING = 0.25          # flag a close that moved more than 25 % since the previous file
BERLIN = ZoneInfo("Europe/Berlin")


@dataclass(frozen=True)
class Bar:
    close: float
    open: float | None = None
    high: float | None = None
    low: float | None = None


def _folder():
    return root() / "data" / "prices"


def _positive(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def _previous_closes(day: str) -> dict[str, float]:
    earlier = sorted(p for p in _folder().glob("*.json") if p.stem < day)
    if not earlier:
        return {}
    data = json.loads(earlier[-1].read_text(encoding="utf-8"))
    return {isin: bar.get("close") for isin, bar in data.get("prices", {}).items()}


def load(day: str, universe: dict[str, Instrument], required: set[str]):
    """Return (bars, errors, warnings). A missing price for a required ISIN is an error."""
    path = _folder() / f"{day}.json"
    if not path.exists():
        return {}, [f"Kursdatei fehlt: data/prices/{day}.json"], []
    data = json.loads(path.read_text(encoding="utf-8"))
    bars, errors, warnings = {}, [], []
    if data.get("date") != day:
        errors.append(f"Datum in der Kursdatei ist {data.get('date')!r}, erwartet {day}")
    for isin, raw in data.get("prices", {}).items():
        if isin not in universe:
            errors.append(f"{isin}: nicht im Universum")
            continue
        try:
            bar = Bar(**raw)
        except TypeError:
            errors.append(f"{isin}: braucht close, optional open, high, low – sonst nichts")
            continue
        if not all(_positive(v) for v in (bar.close, bar.open, bar.high, bar.low) if v is not None):
            errors.append(f"{isin}: Kurse müssen positive Zahlen sein")
            continue
        inner = [v for v in (bar.open, bar.close) if v is not None]
        if (bar.low is not None and bar.low > min(inner)) or (bar.high is not None and bar.high < max(inner)):
            errors.append(f"{isin}: Hoch/Tief passen nicht zu Eröffnung/Schluss")
            continue
        bars[isin] = bar
    errors += [f"{isin}: Kurs fehlt, wird aber gebraucht (Benchmark, Position oder offene Order)"
               for isin in sorted(required - bars.keys())]
    previous = _previous_closes(day)
    for isin in sorted(bars):
        before = previous.get(isin)
        if _positive(before) and abs(bars[isin].close / before - 1) > JUMP_WARNING:
            warnings.append(f"{universe[isin].name}: Schlusskurs {bars[isin].close} weicht mehr als 25 % "
                            f"vom letzten ({before}) ab – bitte prüfen")
    missing = sorted(universe.keys() - bars.keys())
    if missing:
        warnings.append(f"Ohne Kurs heute ({len(missing)}): " + ", ".join(universe[i].name for i in missing))
    return bars, errors, warnings


def _charts(day: str):
    return root() / "data" / "charts" / day


def day_points(chart: dict, day: str) -> list[float]:
    """Mid prices of a get_security_chart answer that fall on day in Europe/Berlin, in time order."""
    points = []
    for p in chart.get("dataPoints") or []:
        price, stamp = p.get("midPrice"), p.get("timestampUtc")
        if not (_positive(price) and isinstance(stamp, str)):
            continue
        when = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(BERLIN)
        if when.date().isoformat() == day:
            points.append((when, price))
    return [price for _, price in sorted(points)]


def add_ohlc(day: str, universe: dict[str, Instrument]):
    """Fill open, high and low in data/prices/DAY.json from the saved charts in data/charts/DAY/.

    open is the first chart point of the day, high and low the extremes of all points and the close.
    The close itself is never changed. Returns (filled ISINs, errors).
    """
    path = _folder() / f"{day}.json"
    if not path.exists():
        return [], [f"Kursdatei fehlt: data/prices/{day}.json"]
    data = json.loads(path.read_text(encoding="utf-8"))
    folder = _charts(day)
    files = sorted(folder.glob("*.json")) if folder.exists() else []
    if not files:
        return [], [f"Keine Kursverläufe in data/charts/{day}/"]
    filled, errors = [], []
    for f in files:
        try:
            chart = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{f.name}: kein gültiges JSON ({exc.msg})")
            continue
        isin = chart.get("isin")
        if isin not in universe:
            errors.append(f"{f.name}: ISIN {isin!r} nicht im Universum")
            continue
        bar = data.get("prices", {}).get(isin)
        if not bar or not _positive(bar.get("close")):
            errors.append(f"{universe[isin].name}: kein Schlusskurs in der Kursdatei – Kursverlauf allein reicht nicht")
            continue
        points = day_points(chart, day)
        if not points:
            errors.append(f"{universe[isin].name}: Kursverlauf hat keine Punkte vom {day}")
            continue
        new = {"open": points[0], "high": max(points + [bar["close"]]), "low": min(points + [bar["close"]])}
        clash = [k for k, v in new.items() if k in bar and bar[k] != v]
        if clash:
            errors.append(f"{universe[isin].name}: {', '.join(clash)} schon anders gesetzt – nicht überschrieben")
            continue
        bar.update(new)
        filled.append(isin)
    if filled:
        data["ohlc"] = ("open/high/low aus dem Kursverlauf (get_security_chart one_day, Punkte etwa alle 10 Minuten), "
                        "close aus der Kursabfrage")
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return filled, errors
