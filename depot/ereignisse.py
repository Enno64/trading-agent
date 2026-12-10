"""Ereignisse & Korridor: index series, measured reactions to big events and a forward corridor.

Everything here is worked out by code from the stored series: S&P 500, Nasdaq and the volatility
indices from FRED, MSCI World, DAX and Euro Stoxx 50 from our ETFs (history from Scalable charts,
then the daily closes of the run). The corridor is a statistical range, not a forecast of direction;
it widens around a recurring kind of date only if the data show such dates move prices more.
"""
import csv
import io
import json
import math
import re
import urllib.request
from datetime import date, timedelta

from .config import root

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}&coed={end}"
# key, name, file id (FRED series or ETF ISIN), kind, implied-volatility series
INDICES = [
    ("msci_world", "MSCI World", "IE00B4L5Y983", "etf", None),
    ("sp500", "S&P 500", "SP500", "fred", "VIXCLS"),
    ("nasdaq", "Nasdaq Composite", "NASDAQCOM", "fred", "VXNCLS"),
    ("dax", "DAX", "DE0005933931", "etf", None),
    ("eurostoxx50", "Euro Stoxx 50", "DE0005933956", "etf", None),
]
VOL_NAMES = {"VIXCLS": "VIX", "VXNCLS": "VXN (Nasdaq-Volatilität)"}
HISTORY_DAYS = 760          # about 25 months
HORIZON = 63                # business days ahead, about three months
REALIZED_DAYS = 60          # for series without an implied volatility
MIN_RECURRING = 8           # fewest past dates before a recurring kind of date may widen the corridor
STEPS = (1, 5, 20)
WINDOW = 2                  # milestones: close before the date to the close of the next trading day
MIN_CASES = 4               # fewest past cases of one company before its own cases set the typical move
DIRECTIONS = ("positiv", "negativ", "neutral")
# short names of macro dates in research/termine.md, checked in this order
MACRO_KEYS = (("FOMC", "Fed"), ("EZB", "EZB"), ("CPI", "US-CPI"), ("Arbeitsmarkt", "US-Arbeitsmarkt"),
              ("Euroraum-Inflation", "Euro-Inflation"))
# each view is counted once, on the index the date matters most for; reports: the first index of the report
MAIN_INDEX = {"Fed": "sp500", "US-CPI": "sp500", "US-Arbeitsmarkt": "sp500", "EZB": "eurostoxx50",
              "Euro-Inflation": "eurostoxx50"}
MIN_BASE = 8                # fewest comparable past dates before they, not all trading days, set the rule of thumb


def folder():
    return root() / "data" / "indices"


def read(fid: str) -> list[tuple[str, float, str]]:
    p = folder() / f"{fid}.csv"
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return sorted((r["date"], float(r["close"]), r.get("resolution") or "täglich") for r in csv.DictReader(f))


def write(fid: str, rows) -> None:
    p = folder() / f"{fid}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "close", "resolution"])
        for d, v, res in sorted(rows):
            w.writerow([d, f"{v:g}", res])


def _fred(sid: str, start: str, end: str) -> list[tuple[str, float, str]]:
    with urllib.request.urlopen(FRED.format(sid=sid, start=start, end=end), timeout=30) as r:
        text = r.read().decode("utf-8")
    out = []
    for rec in csv.reader(io.StringIO(text)):
        if len(rec) == 2 and rec[0][:2] in ("19", "20"):
            try:
                out.append((rec[0], float(rec[1]), "täglich"))
            except ValueError:
                continue
    return out


def update(day: str) -> list[str]:
    """FRED series fresh from the source; ETF closes of the day appended from the price file."""
    start = (date.fromisoformat(day) - timedelta(days=HISTORY_DAYS)).isoformat()
    msgs = []
    for sid in [i[2] for i in INDICES if i[3] == "fred"] + list(VOL_NAMES):
        try:
            rows = _fred(sid, start, day)
        except OSError as exc:
            msgs.append(f"{sid}: nicht abrufbar ({exc})")
            continue
        if rows:
            write(sid, rows)
            msgs.append(f"{sid}: {len(rows)} Werte bis {rows[-1][0]}")
    p = root() / "data" / "prices" / f"{day}.json"
    prices = json.loads(p.read_text(encoding="utf-8")).get("prices", {}) if p.exists() else {}
    for _, name, isin, kind, _ in INDICES:
        if kind != "etf":
            continue
        rows = [r for r in read(isin) if r[0] != day]
        if isin in prices and prices[isin].get("close"):
            rows.append((day, float(prices[isin]["close"]), "täglich"))
            write(isin, rows)
            msgs.append(f"{name}: Schlusskurs {day} übernommen")
        else:
            msgs.append(f"{name}: kein Kurs für {day} in der Kursdatei")
    return msgs


# --- measuring -------------------------------------------------------------------------------

def bdays_after(d: str, k: int) -> str:
    cur = date.fromisoformat(d)
    while k > 0:
        cur += timedelta(days=1)
        if cur.weekday() < 5:
            k -= 1
    return cur.isoformat()


def _gap(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _near(rows, target: str, tol: int):
    """The point closest to target within tol calendar days, preferring the later one."""
    best = None
    for d, v, res in rows:
        g = abs(_gap(target, d))
        if g <= tol and (best is None or g < best[0] or (g == best[0] and d > best[1])):
            best = (g, d, v, res)
    return best


def reaction(rows, event_date: str, days_low: int = 20) -> dict | None:
    """Change after 1, 5 and 20 business days and the lowest point, against the last close before the event."""
    before = [r for r in rows if r[0] < event_date]
    if not before or _gap(before[-1][0], event_date) > 5:
        return None
    base_d, base_v, base_res = before[-1]
    out = {"base": base_d}
    for k in STEPS:
        target = bdays_after(base_d, k)
        p = _near(rows, target, 0 if k == 1 else 2)
        ok = p is not None and (k > 1 or (base_res == "täglich" and p[3] == "täglich"))
        out[f"r{k}"] = round(p[2] / base_v - 1, 4) if ok else None
    end = bdays_after(base_d, days_low)
    window = [v for d, v, res in rows if base_d < d <= end and res != "monatlich"]
    out["low"] = round(min(window) / base_v - 1, 4) if len(window) >= days_low // 3 else None
    return out


def _daily_returns(rows):
    """Log returns between points one business day apart, keyed by the later date."""
    out = {}
    for (d0, v0, r0), (d1, v1, r1) in zip(rows, rows[1:]):
        if r0 == "täglich" and r1 == "täglich" and bdays_after(d0, 1) == d1:
            out[d1] = math.log(v1 / v0)
    return out


def recurring_check(rows, dates: list[str]) -> dict:
    """Do these dates move this index more than other days? Extra variance only if the data say so."""
    rets = _daily_returns(rows)
    hits = [(d, rets[d]) for d in dates if d in rets]
    on = [v for _, v in hits]
    off = [v for d, v in rets.items() if d not in dates]
    if not on or not off:
        return {"n": len(on), "rms_on": None, "rms_off": None, "extra_var": 0.0, "widen": False,
                "max_move": None, "max_date": None, "up": None}
    var_on, var_off = sum(x * x for x in on) / len(on), sum(x * x for x in off) / len(off)
    widen = len(on) >= MIN_RECURRING and var_on > var_off
    big_d, big_v = max(hits, key=lambda h: abs(h[1]))
    return {"n": len(on), "rms_on": round(math.sqrt(var_on), 5), "rms_off": round(math.sqrt(var_off), 5),
            "extra_var": var_on - var_off if widen else 0.0, "widen": widen,
            "max_move": round(math.exp(big_v) - 1, 4), "max_date": big_d, "up": sum(1 for v in on if v > 0)}


def move(rows, d: str, k: int = WINDOW) -> float | None:
    """Change from the last close before d to the k-th trading day after it, daily closes only."""
    i = max((n for n, r in enumerate(rows) if r[0] < d), default=None)
    if i is None or i + k >= len(rows) or _gap(rows[i][0], d) > 5:
        return None
    span = rows[i:i + k + 1]
    if any(r[2] != "täglich" for r in span) or _gap(span[0][0], span[-1][0]) > k + 5 or span[1][0] < d:
        return None
    return round(span[-1][1] / span[0][1] - 1, 4)


def _windows(rows, k: int = WINDOW) -> list[float]:
    """Every k-trading-day change over the stored daily closes."""
    return [rows[n + k][1] / rows[n][1] - 1 for n in range(len(rows) - k)
            if all(r[2] == "täglich" for r in rows[n:n + k + 1])]


def normal_move(rows, k: int = WINDOW) -> float | None:
    """Typical size (root mean square) of a k-trading-day change over all stored daily closes."""
    vals = _windows(rows, k)
    return round(math.sqrt(sum(v * v for v in vals) / len(vals)), 4) if len(vals) >= 20 else None


def is_hit(direction: str, m: float, normal: float) -> bool:
    """Positive: the index rose; negative: it fell; neutral: it moved less than in an ordinary window."""
    return m > 0 if direction == "positiv" else m < 0 if direction == "negativ" else abs(m) < normal


def rates(moves: list[float], normal: float) -> dict:
    """How often each direction would have been right on these windows."""
    n = len(moves)
    return {"n": n, **{d: round(sum(1 for m in moves if is_hit(d, m, normal)) / n, 4) if n else None
                       for d in DIRECTIONS}}


def _stats(cases: list[tuple[str, float]], basis: str) -> dict:
    big = max(cases, key=lambda c: abs(c[1])) if cases else (None, None)
    return {"basis": basis, "n": len(cases),
            "rms": round(math.sqrt(sum(v * v for _, v in cases) / len(cases)), 4) if cases else None,
            "up": sum(1 for _, v in cases if v > 0), "max_move": big[1], "max_date": big[0],
            "cases": [{"date": d, "move": v} for d, v in cases]}


def macro_key(title: str) -> str:
    for word, key in MACRO_KEYS:
        if word in title:
            return key
    return "Termin"


def view_key(d: str, key: str) -> str:
    return f"{d}|{key}"


def daily_sigma(rows, vol_rows) -> tuple[float | None, str]:
    if vol_rows:
        d, v, _ = vol_rows[-1]
        return v / 100 / math.sqrt(252), f"{v:g} am {d}"
    rets = list(_daily_returns(rows).values())[-REALIZED_DAYS:]
    if len(rets) < 20:
        return None, "zu wenige Tageskurse"
    mean = sum(rets) / len(rets)
    sd = math.sqrt(sum((x - mean) ** 2 for x in rets) / (len(rets) - 1))
    return sd, f"Schwankung der letzten {len(rets)} Handelstage"


def corridor(last_date: str, last_value: float, sd: float, bumps: dict[str, float]) -> list[dict]:
    out = [{"date": last_date, "lo68": last_value, "hi68": last_value, "lo95": last_value, "hi95": last_value}]
    var, d = 0.0, last_date
    for _ in range(HORIZON):
        d = bdays_after(d, 1)
        var += sd * sd + bumps.get(d, 0.0)
        s = math.sqrt(var)
        out.append({"date": d, "lo68": round(last_value * math.exp(-s), 2), "hi68": round(last_value * math.exp(s), 2),
                    "lo95": round(last_value * math.exp(-1.96 * s), 2), "hi95": round(last_value * math.exp(1.96 * s), 2)})
    return out


DATE_RE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")


def upcoming(day: str, until: str) -> list[dict]:
    """Dated rows of the macro table in research/termine.md between day and until (last date in the first cell).

    The table of other companies' reports (Branchen-Termine) is left out: those dates never block anything."""
    p = root() / "research" / "termine.md"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") and "Branchen" in line:
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or not line.lstrip().startswith("|"):
            continue
        found = DATE_RE.findall(cells[0])
        if not found:
            continue
        dd, mm, yy = found[-1]
        try:
            d = date(int(yy), int(mm), int(dd)).isoformat()
        except ValueError:
            continue
        if day < d <= until:
            first = cells[-1].split()[0] if cells[-1] else ""
            status = first if first in ("bestätigt", "unbestätigt") else ""
            out.append({"date": d, "title": cells[1][:80], "status": status})
    seen, uniq = set(), []
    for u in sorted(out, key=lambda x: x["date"]):
        if (u["date"], u["title"]) not in seen:
            seen.add((u["date"], u["title"]))
            uniq.append(u)
    return uniq


def load_catalog() -> dict:
    p = root() / "research" / "ereignisse.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"events": []}


SECTORS = ("Notenbanken & Zinsen", "Konjunktur & Inflation", "Handel & Zölle", "Energie & Rohstoffe",
           "Geopolitik & Konflikte", "Politik & Regierungen", "Tech, KI & Unternehmen")


def problems(cat: dict) -> list[str]:
    out, ids = [], set()
    for n, e in enumerate(cat.get("events", []), 1):
        name = e.get("id") or f"Ereignis {n}"
        if not e.get("id") or e["id"] in ids:
            out.append(f"{name}: id fehlt oder doppelt")
        ids.add(e.get("id"))
        try:
            date.fromisoformat(e.get("date", ""))
        except ValueError:
            out.append(f"{name}: date ist kein Datum (YYYY-MM-DD)")
        if e.get("sector") not in SECTORS:
            out.append(f"{name}: sector {e.get('sector')!r} – erlaubt: {', '.join(SECTORS)}")
        if not str(e.get("url", "")).startswith("https://"):
            out.append(f"{name}: url (Quelle, https) fehlt")
        if not str(e.get("title") or "").strip() or len(e.get("title", "")) > 45:
            out.append(f"{name}: title fehlt oder ist länger als 45 Zeichen")
    for s in cat.get("scenarios", []):
        if s.get("analog") is not None and s["analog"] not in ids:
            out.append(f"Szenario {s.get('radar')}: Vergleichsfall {s['analog']!r} steht nicht unter events")
    keys = {k for k, *_ in INDICES}
    shorts = set()
    for rep in cat.get("reports", []):
        name = rep.get("short") or rep.get("company") or "Bericht"
        if not rep.get("short") or rep["short"] in shorts or not rep.get("company"):
            out.append(f"{name}: short fehlt oder doppelt, oder company fehlt")
        shorts.add(rep.get("short"))
        if not rep.get("indices") or set(rep["indices"]) - keys:
            out.append(f"{name}: indices – erlaubt: {', '.join(sorted(keys))}")
        for d in rep.get("past", []) + ([rep["next"]] if rep.get("next") else []):
            try:
                date.fromisoformat(d)
            except (TypeError, ValueError):
                out.append(f"{name}: {d!r} ist kein Datum (YYYY-MM-DD)")
        if rep.get("next") and rep.get("next_status") not in ("bestätigt", "unbestätigt"):
            out.append(f"{name}: next_status muss „bestätigt“ oder „unbestätigt“ sein")
    for vk, v in (cat.get("views") or {}).items():
        d, _, key = vk.partition("|")
        try:
            date.fromisoformat(d)
        except ValueError:
            out.append(f"Einschätzung {vk}: Schlüssel muss „YYYY-MM-DD|Kürzel“ sein")
        if not isinstance(v, dict) or v.get("direction") not in DIRECTIONS:
            out.append(f"Einschätzung {vk}: direction – erlaubt: {', '.join(DIRECTIONS)}")
        elif not str(v.get("reason") or "").strip() or re.search(r"https?://|<|>", v["reason"]):
            out.append(f"Einschätzung {vk}: reason fehlt oder enthält Links/spitze Klammern")
    return out


def report_cases(rows, cat: dict, index_key: str) -> tuple[dict, list[tuple[str, float]]]:
    """Measured moves of this index around the past reports, per company and pooled over all companies."""
    per, pooled = {}, []
    for rep in cat.get("reports", []):
        if index_key not in rep.get("indices", []):
            continue
        got = [(d, m) for d in sorted(rep.get("past", [])) if (m := move(rows, d)) is not None]
        per[rep["short"]] = got
        pooled += got
    return per, sorted(set(pooled))                       # a day with several reports counts once


def milestones(day: str, until: str, cat: dict, dates_upcoming: list[dict]) -> list[dict]:
    """Upcoming dates in the horizon: macro dates for every index and the reports of index companies."""
    out = []
    recurring = cat.get("recurring") or {}
    for u in dates_upcoming:
        label = next((lab for lab, rec in recurring.items() if rec.get("match") and rec["match"] in u["title"]), None)
        key = macro_key(u["title"])
        out.append({"date": u["date"], "key": key, "label": key, "title": u["title"], "kind": "termin",
                    "status": u.get("status", ""), "recurring": label, "indices": None,
                    **{k: u[k] for k in ("p", "p_title", "url") if k in u}})
    for rep in cat.get("reports", []):
        d = rep.get("next")
        if d and day < d <= until:
            out.append({"date": d, "key": rep["short"], "label": rep["short"],
                        "title": f"{rep['company']}: {rep.get('next_what') or 'Quartalszahlen'}", "kind": "bericht",
                        "status": rep.get("next_status", ""), "source": rep.get("next_source", ""),
                        "indices": rep.get("indices", [])})
    views = cat.get("views") or {}
    for m in out:
        v = views.get(view_key(m["date"], m["key"]))
        m["view"] = {k: v.get(k) for k in ("direction", "reason", "added")} if isinstance(v, dict) else None
    return sorted(out, key=lambda m: (m["date"], m["kind"] != "termin", m["key"]))


def missing_views(day: str) -> list[str]:
    cat = load_catalog()
    ms = milestones(day, bdays_after(day, HORIZON), cat, upcoming(day, bdays_after(day, HORIZON)))
    return [f"{view_key(m['date'], m['key'])} ({m['title']})" for m in ms if not m["view"]]


def _report_of(cat: dict, key: str) -> dict | None:
    return next((r for r in cat.get("reports", []) if r.get("short") == key), None)


def main_index(key: str, rep: dict | None) -> str:
    if rep:
        return (rep.get("indices") or ["msci_world"])[0]
    return MAIN_INDEX.get(key, "msci_world")


def kind_of(key: str, rep: dict | None) -> str:
    """Kind of date for the learning loop: the macro date, or reports."""
    return "Quartalszahlen" if rep else key


def base_rates(rows, d: str, cat: dict, key: str, rep: dict | None, index_key: str) -> dict:
    """Rule of thumb for a view on date d: how often each direction came true on this index before d –
    on comparable dates (past dates of the same kind, past reports) if there are enough, else on all days.
    Only closes before d count, so the rule knows nothing Metis could not have known."""
    past = [r for r in rows if r[0] < d]
    normal = normal_move(past)
    if normal is None:
        return {"basis": "zu wenig Kurse", "n": 0, "normal": None, **{x: None for x in DIRECTIONS}}
    cases, basis = [], ""
    if rep:
        per, pooled = report_cases(past, cat, index_key)
        cases, basis = [m for _, m in pooled], "frühere Berichte großer Indexwerte"
    else:
        for label, rec in (cat.get("recurring") or {}).items():
            if rec.get("match") and macro_key(rec["match"]) == key:
                cases = [m for x in rec.get("dates") or [] if x < d and (m := move(past, x)) is not None]
                basis = f"frühere Termine ({label})"
    if len(cases) < MIN_BASE:
        cases, basis = _windows(past), "alle Handelstage"
    return {"basis": basis, "normal": normal, **rates(cases, normal)}


def view_results(day: str, start: str = "", cat: dict | None = None) -> list[dict]:
    """Each view whose date is between start and day, measured once on its main index: did the index move the
    way Metis expected, and how often would the rule of thumb (the base rate of that direction) have been right?

    Positive is a hit if the index rose over the window, negative if it fell, neutral if the move stayed under
    the typical size of such a window before the date. The other indices stay as detail."""
    cat = cat or load_catalog()
    series = {key: (name, [r for r in read(fid) if r[0] <= day]) for key, name, fid, _, _ in INDICES}
    out = []
    for vk, v in sorted((cat.get("views") or {}).items()):
        d, _, key = vk.partition("|")
        if not (start <= d <= day) or not isinstance(v, dict) or v.get("direction") not in DIRECTIONS:
            continue
        rep = _report_of(cat, key)
        main = main_index(key, rep)
        keys = rep["indices"] if rep else [k for k, *_ in INDICES]
        detail = {}
        for k in keys:
            name, rows = series.get(k, ("", []))
            m = move(rows, d)
            if m is not None:
                normal = normal_move([r for r in rows if r[0] < d]) or 0.0
                detail[name] = {"move": m, "hit": is_hit(v["direction"], m, normal)}
        name, rows = series.get(main, ("", []))
        m = move(rows, d)
        base = base_rates(rows, d, cat, key, rep, main)
        measured = m is not None and base["normal"] is not None
        hit = is_hit(v["direction"], m, base["normal"]) if measured else None
        out.append({"date": d, "key": key, "title": rep["company"] if rep else key, "kind": kind_of(key, rep),
                    "direction": v["direction"], "index": main, "index_name": name, "move": m if measured else None,
                    "hit": hit, "normal": base["normal"], "base": base,
                    "expected": base[v["direction"]] if measured else None,
                    "naive": {x: is_hit(x, m, base["normal"]) for x in ("neutral", "positiv")} if measured else None,
                    "moves": detail, "hits": int(bool(hit)), "n": int(measured)})
    return out


def score(results: list[dict]) -> dict:
    """Metis against the rule of thumb and two naive strategies, on the same measured dates, each counted once."""
    got = [r for r in results if r["n"]]
    return {"n": len(got), "hits": sum(r["hits"] for r in got),
            "expected": round(sum(r["expected"] for r in got), 2),
            "always_neutral": sum(1 for r in got if r["naive"]["neutral"]),
            "always_positive": sum(1 for r in got if r["naive"]["positiv"])}


def build(day: str, radar_rows: list[dict] | None = None) -> dict:
    """Everything the dashboard draws, for each index."""
    cat = load_catalog()
    events = sorted(cat.get("events", []), key=lambda e: e["date"])
    radar_by_slug = {r["slug"]: r for r in radar_rows or []}
    horizon_end = bdays_after(day, HORIZON)
    dates_upcoming = upcoming(day, horizon_end)
    # Polymarket probability for an upcoming date: a rate-decision market that resolves within two days of it
    for u in dates_upcoming:
        if not any(w in u["title"] for w in ("FOMC", "Fed")):
            continue
        cands = [r for r in radar_rows or [] if r.get("sector") == "Notenbanken & Zinsen" and r.get("end")
                 and abs(_gap(u["date"], r["end"])) <= 2]
        if cands:
            r = min(cands, key=lambda r: (abs(_gap(u["date"], r["end"])), -r.get("volume", 0)))
            u.update({"p": r["p"], "p_title": r.get("title"), "url": r.get("url")})
    ms_all = milestones(day, horizon_end, cat, dates_upcoming)
    out_indices, reactions = [], {e["id"]: {} for e in events}
    for key, name, fid, kind, vol in INDICES:
        rows = [r for r in read(fid) if r[0] <= day]
        if len(rows) < 30:
            continue
        for e in events:
            reactions[e["id"]][key] = reaction(rows, e["date"])
        checks = {}
        bumps = {}
        for label, rec in (cat.get("recurring") or {}).items():
            chk = recurring_check(rows, rec.get("dates", []))
            checks[label] = chk
            for u in dates_upcoming:
                if rec.get("match") and rec["match"] in u["title"]:
                    u["kind"] = label                                   # the page shows the past moves on such dates
                    if chk["widen"]:
                        bumps[u["date"]] = chk["extra_var"]
        sd, sd_source = daily_sigma(rows, read(vol) if vol else [])
        last_d, last_v, _ = rows[-1]
        band = corridor(last_d, last_v, sd, bumps) if sd else []
        scen = []
        for s in cat.get("scenarios", []):
            r = radar_by_slug.get(s.get("radar"))
            if not r:
                continue
            analog = next((e for e in events if e["id"] == s.get("analog")), None)
            low = None
            if analog:
                rx = reaction(rows, analog["date"], s.get("days", 20))
                low = rx["low"] if rx else None
            scen.append({"title": r.get("title"), "p": r.get("p"), "end": r.get("end"), "url": r.get("url"),
                         "analog": analog["title"] if analog else None, "analog_date": analog["date"] if analog else None,
                         "low": low})
        per, pooled = report_cases(rows, cat, key)
        normal = normal_move(rows)
        ms = []
        for m in ms_all:
            if m["indices"] is not None and key not in m["indices"]:
                continue
            if m["kind"] == "bericht":
                own = per.get(m["key"], [])
                cmp = (_stats(own, "eigene Berichte") if len(own) >= MIN_CASES else
                       _stats(pooled, "Berichte großer Indexwerte") if len(pooled) >= MIN_CASES else
                       {"basis": "gewöhnliche Tage", "n": 0, "rms": normal})
                if len(own) < MIN_CASES:
                    cmp["own"] = [{"date": d, "move": v} for d, v in own]
            elif m["recurring"]:
                dates = (cat["recurring"][m["recurring"]].get("dates") or [])
                cmp = _stats([(d, v) for d in dates if (v := move(rows, d)) is not None], m["recurring"])
            else:
                cmp = {"basis": "gewöhnliche Tage", "n": 0, "rms": normal}
            cmp["normal"] = normal
            ms.append({**{k: v for k, v in m.items() if k != "indices"}, "cmp": cmp})
        out_indices.append({
            "key": key, "name": name, "kind": kind, "source": "FRED" if kind == "fred" else f"ETF {fid} (Scalable)",
            "series": [{"date": d, "close": v, "resolution": res} for d, v, res in rows
                       if d >= (date.fromisoformat(day) - timedelta(days=HISTORY_DAYS - 10)).isoformat()],
            "last_date": last_d, "last": last_v, "sigma_daily": None if sd is None else round(sd, 5),
            "sigma_source": (VOL_NAMES.get(vol, "") + " " + sd_source).strip(), "band": band,
            "recurring": checks, "scenarios": scen, "milestones": ms})
    pattern = {}
    for idx in out_indices:
        rows_ = []
        for sector in SECTORS:
            got = [reactions[e["id"]].get(idx["key"]) for e in events if e["sector"] == sector]
            got = [g for g in got if g]
            if not got:
                continue
            def mean(k):
                vals = [g[k] for g in got if g.get(k) is not None]
                return (round(sum(vals) / len(vals), 4), len(vals)) if vals else (None, 0)
            r5, n5 = mean("r5")
            rows_.append({"sector": sector, "n": len(got), "r1": mean("r1")[0], "r5": r5, "r20": mean("r20")[0],
                          "down5": sum(1 for g in got if g.get("r5") is not None and g["r5"] < 0), "n5": n5})
        pattern[idx["key"]] = rows_
    from . import prognosen                                    # options and self-test, weekly (Fridays)
    pr = prognosen.latest(day)
    if pr:
        for idx in out_indices:
            test = pr.get({"sp500": "corridor_sp500", "nasdaq": "corridor_nasdaq"}.get(idx["key"], ""))
            if test:
                idx["selftest"] = {**test, "as_of": pr["date"]}
            if idx["key"] == "sp500" and pr.get("sp_options"):
                idx["options"] = pr["sp_options"]
                idx["options_band"] = prognosen.options_band(pr, idx["last_date"], idx["last"],
                                                             [b_["date"] for b_ in idx["band"]])
    results = view_results(day, cat=cat)
    views = {"recent": results[-12:], **score(results)}
    return {"date": day, "horizon_end": horizon_end, "indices": out_indices, "upcoming": dates_upcoming, "views": views,
            "events": [{**{k: e.get(k) for k in ("id", "date", "title", "sector", "url", "note")},
                        "reactions": reactions[e["id"]]} for e in events],
            "patterns": pattern}


def week_events(day: str) -> list[dict]:
    """Events of the week of day with the measured reaction so far (for the weekly review)."""
    d = date.fromisoformat(day)
    monday = (d - timedelta(days=d.weekday())).isoformat()
    out = []
    for e in load_catalog().get("events", []):
        if monday <= e.get("date", "") <= day:
            moves = {}
            for key, name, fid, kind, _ in INDICES:
                rows = [r for r in read(fid) if r[0] <= day]
                rx = reaction(rows, e["date"]) if rows else None
                if rx and rx.get("r1") is not None:
                    moves[name] = rx["r1"]
            out.append({"date": e["date"], "title": e["title"], "moves": moves})
    return out


def week_views(day: str) -> dict:
    """Views measured this week (from the last trading day of the week before, whose window closes this week)
    and the record so far."""
    from . import kalender
    d = date.fromisoformat(day)
    start = kalender.previous_trading_day((d - timedelta(days=d.weekday())).isoformat())
    cat = load_catalog()
    alls = [r for r in view_results(day, cat=cat) if r["n"]]
    return {"week": [r for r in alls if start <= r["date"]], **score(alls)}
