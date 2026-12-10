"""Prognosen der Notenbank-Modelle und Optionsmärkte, mit ihrer bisherigen Treffsicherheit.

Abgerufen wird freitags (`python -m depot prognosen TAG`), gespeichert unter data/prognosen/TAG.json:

- GDPNow (Atlanta Fed, über FRED): US-Wachstum im laufenden Quartal.
- Rezessionswahrscheinlichkeit in 12 Monaten nach dem Zinskurven-Modell der NY Fed (Estrella/Mishkin), mit
  ihren veröffentlichten Koeffizienten aus FRED-Monatsdaten berechnet; stimmt mit der Datei der NY Fed überein.
- Rezessionswahrscheinlichkeit jetzt (Chauvet/Piger, über FRED).
- Inflations-Nowcast der Cleveland Fed (US-Verbraucherpreise im laufenden bzw. noch nicht gemeldeten Monat).
- Zinserwartungen aus Optionen (Market Probability Tracker der Atlanta Fed).
- S&P 500 in 6 und 12 Monaten aus Optionen (Market-Based Probabilities der Minneapolis Fed).
- Selbsttest des Korridors: wie oft S&P 500 und Nasdaq tatsächlich im 68- und 95-%-Band aus VIX bzw. VXN landeten.

Jede Prognose wird an dem gemessen, was später tatsächlich kam; alles nur beobachten.
"""
import csv
import io
import json
import math
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta

from .config import root

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"
CLEVELAND = "https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_{kind}.json?sc_lang=en"
ATLANTA = ("https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/"
           "market-probability-tracker/mpt_histdata.xlsx")
MINNEAPOLIS = "https://www.minneapolisfed.org/-/media/files/banking/mpd/mpd_stats.csv"
PAGES = {
    "gdpnow": "https://www.atlantafed.org/cqer/research/gdpnow",
    "nyfed": "https://www.newyorkfed.org/research/capital_markets/ycfaq",
    "chauvet": "https://fred.stlouisfed.org/series/RECPROUSM156N",
    "cleveland": "https://www.clevelandfed.org/indicators-and-data/inflation-nowcasting",
    "atlanta": "https://www.atlantafed.org/cenfis/market-probability-tracker",
    "minneapolis": "https://www.minneapolisfed.org/banking/current-and-historical-market--based-probabilities",
}
UA = {"User-Agent": "Mozilla/5.0 (trading-agent; Python urllib)"}
NYFED_ALPHA, NYFED_BETA = -0.5333, -0.6330      # published coefficients of the NY Fed yield-curve model
BANDS = (1.0, 1.96)                              # 68 % and 95 % in standard deviations
HORIZONS = (1, 5, 20, 63)
XLSX_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


# --- fetching -----------------------------------------------------------------------------------------

def _get(url: str, timeout: int = 60) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def parse_fred(text: str) -> list[tuple[str, float]]:
    out = []
    for rec in csv.reader(io.StringIO(text)):
        if len(rec) == 2 and rec[0][:2] in ("18", "19", "20"):
            try:
                out.append((rec[0], float(rec[1])))
            except ValueError:
                continue
    return out


def fred(sid: str, start: str) -> list[tuple[str, float]]:
    return parse_fred(_get(FRED.format(sid=sid, start=start)).decode("utf-8"))


# --- pure calculations ------------------------------------------------------------------------------

def phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bond_equivalent(discount: float) -> float:
    """3-month T-bill yield from the discount basis (in percent) to the bond-equivalent basis, as the NY Fed does."""
    d = discount / 100
    return 365 * d / (360 - d * 91) * 100


def nyfed_probability(spread: float) -> float:
    return phi(NYFED_ALPHA + NYFED_BETA * spread)


def _month(d: str) -> str:
    return d[:7]


def _add_months(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f"{y + m // 12}-{m % 12 + 1:02d}"


def _brier(pairs: list[tuple[float, int]]) -> float | None:
    return round(sum((p - o) ** 2 for p, o in pairs) / len(pairs), 4) if pairs else None


def recession_12m(gs10, tb3ms, usrec) -> dict | None:
    """NY Fed model: the spread of a month gives the probability of a recession twelve months later."""
    t = {_month(d): v for d, v in tb3ms}
    spreads = [(_month(d), v - bond_equivalent(t[_month(d)])) for d, v in gs10 if _month(d) in t]
    if not spreads:
        return None
    rec = {_month(d): int(v) for d, v in usrec}
    known_until = _add_months(max(rec), -12) if rec else ""      # NBER dates the latest year late: leave it out
    pairs = [(nyfed_probability(s), rec[_add_months(m, 12)]) for m, s in spreads
             if _add_months(m, 12) in rec and _add_months(m, 12) <= known_until]
    base = sum(o for _, o in pairs) / len(pairs) if pairs else None
    m, s = spreads[-1]
    high = [(p, o) for p, o in pairs if p >= 0.3]
    return {"value": round(nyfed_probability(s) * 100, 1), "unit": "%", "as_of": m, "target": _add_months(m, 12),
            "spread": round(s, 2),
            "history": [{"month": _add_months(mm, 12), "value": round(nyfed_probability(ss) * 100, 1)}
                        for mm, ss in spreads[-24:]],
            "track": {"kind": "brier", "n": len(pairs), "brier": _brier(pairs),
                      "brier_base": _brier([(base, o) for _, o in pairs]) if base is not None else None,
                      "since": _add_months(spreads[0][0], 12),
                      "high_n": len(high), "high_hit": sum(o for _, o in high)}}


def recession_now(probs, usrec) -> dict | None:
    if not probs:
        return None
    rec = {_month(d): int(v) for d, v in usrec}
    known_until = _add_months(max(rec), -12) if rec else ""
    pairs = [(v / 100, rec[_month(d)]) for d, v in probs if _month(d) in rec and _month(d) <= known_until]
    base = sum(o for _, o in pairs) / len(pairs) if pairs else None
    d, v = probs[-1]
    return {"value": round(v, 1), "unit": "%", "as_of": _month(d),
            "track": {"kind": "brier", "n": len(pairs), "brier": _brier(pairs),
                      "brier_base": _brier([(base, o) for _, o in pairs]) if base is not None else None,
                      "since": _month(probs[0][0])}}


def _quarter(d: str) -> str:
    return f"Q{(int(d[5:7]) - 1) // 3 + 1} {d[:4]}"


def gdpnow(nowcasts, actual) -> dict | None:
    if not nowcasts:
        return None
    act = dict(actual)
    pairs = [(d, n, act[d]) for d, n in nowcasts if d in act]
    errs = [abs(n - a) for _, n, a in pairs]
    d, v = nowcasts[-1]
    return {"value": round(v, 2), "unit": "% p. a.", "as_of": _quarter(d),
            "track": {"kind": "mae", "n": len(pairs), "mae": round(sum(errs) / len(errs), 2) if errs else None,
                      "unit": "Pp", "since": _quarter(pairs[0][0]) if pairs else None,
                      "cases": [{"period": _quarter(q), "forecast": round(n, 2), "actual": round(a, 2)}
                                for q, n, a in pairs[-4:]]}}


def _last_value(series: dict) -> float | None:
    vals = [x.get("value") for x in series.get("data", []) if x.get("value") not in ("", None)]
    return float(vals[-1]) if vals else None


def _charts(doc) -> dict[str, dict]:
    """Cleveland Fed chart file: one chart per reference month, keyed YYYY-MM, with the last value per series."""
    out = {}
    for c in doc:
        ym = c.get("chart", {}).get("subcaption", "")
        try:
            key = f"{int(ym.split('-')[0]):04d}-{int(ym.split('-')[1]):02d}"
        except (ValueError, IndexError):
            continue
        out[key] = {s.get("seriesname"): _last_value(s) for s in c.get("dataset", [])}
        out[key]["_as_of"] = (c.get("chart", {}).get("_comment") or "")[:10]
    return out


def inflation(month_doc, year_doc) -> dict | None:
    months = _charts(month_doc)
    years = _charts(year_doc) if year_doc else {}
    if not months:
        return None
    done = [(k, v) for k, v in sorted(months.items())
            if v.get("CPI Inflation") is not None and v.get("Actual CPI Inflation") is not None]
    last_done = done[-1][0] if done else ""
    open_ = [(k, v) for k, v in sorted(months.items())                  # a month never reported (as Oct 2025 in
             if k > last_done and v.get("CPI Inflation") is not None     # the shutdown) is not waiting any more
             and v.get("Actual CPI Inflation") is None]
    if not open_:
        return None
    k, v = open_[0]                                   # the oldest month not yet reported is the next release
    errs = [abs(x["CPI Inflation"] - x["Actual CPI Inflation"]) for _, x in done]
    naive = [abs(done[i - 1][1]["Actual CPI Inflation"] - done[i][1]["Actual CPI Inflation"]) for i in range(1, len(done))]
    yy = years.get(k, {}).get("CPI Inflation")
    return {"value": round(v["CPI Inflation"], 2), "unit": "% zum Vormonat", "as_of": v["_as_of"], "month": k,
            "core": round(v["Core CPI Inflation"], 2) if v.get("Core CPI Inflation") is not None else None,
            "yoy": round(yy, 2) if yy is not None else None,
            "later": [{"month": kk, "value": round(vv["CPI Inflation"], 2)} for kk, vv in open_[1:3]],
            "track": {"kind": "mae", "n": len(errs), "mae": round(sum(errs) / len(errs), 3) if errs else None,
                      "mae_naive": round(sum(naive) / len(naive), 3) if naive else None, "unit": "Pp",
                      "since": done[0][0] if done else None,
                      "cases": [{"period": kk, "forecast": round(x["CPI Inflation"], 2),
                                 "actual": round(x["Actual CPI Inflation"], 2)} for kk, x in done[-4:]]}}


def _excel_date(serial) -> str:
    return (date(1899, 12, 30) + timedelta(days=int(float(serial)))).isoformat()


def xlsx_rows(data: bytes, sheet: int):
    """Rows of one worksheet of an .xlsx file as lists of strings (shared strings resolved), streaming."""
    z = zipfile.ZipFile(io.BytesIO(data))
    strings = []
    if "xl/sharedStrings.xml" in z.namelist():
        strings = ["".join(t.text or "" for t in si.iter(XLSX_NS + "t"))
                   for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(XLSX_NS + "si")]
    with z.open(f"xl/worksheets/sheet{sheet}.xml") as f:
        for _, el in ET.iterparse(f):
            if el.tag == XLSX_NS + "row":
                row = []
                for c in el.iter(XLSX_NS + "c"):
                    v = c.find(XLSX_NS + "v")
                    row.append("" if v is None else (strings[int(v.text)] if c.get("t") == "s" else v.text))
                yield row
                el.clear()


def _range_bp(text: str) -> tuple[float, float] | None:
    try:
        lo, hi = (float(x.strip().replace("bps", "")) for x in text.split("-"))
        return lo, hi
    except ValueError:
        return None


def fed_options(rows, sofr) -> dict | None:
    """Atlanta Fed: for each 3-month window, the chance that average SOFR ends above or below today's target range."""
    by_date: dict[str, dict] = {}
    for r in rows:
        if len(r) < 5 or r[0] == "date" or r[3] not in ("Prob: hike", "Prob: cut", "Rate: mean"):
            continue
        try:
            w = _excel_date(r[1])
            val = float(r[4])
        except ValueError:
            continue
        by_date.setdefault(r[0], {"range": r[2], "windows": {}})["windows"].setdefault(w, {})[r[3]] = val
    if not by_date:
        return None
    last = max(by_date)
    cur = by_date[last]
    windows = [{"start": w, "hike": round(x.get("Prob: hike", 0), 1), "cut": round(x.get("Prob: cut", 0), 1),
                "mean_rate": round(x["Rate: mean"] / 100, 2) if "Rate: mean" in x else None}
               for w, x in sorted(cur["windows"].items()) if w >= last][:4]
    # track: about three months ahead, one observation per week, against the realised average SOFR in the window
    s = sorted(sofr)
    pairs_h, pairs_c, seen = [], [], set()
    for d in sorted(by_date):
        wk = date.fromisoformat(d).isocalendar()[:2]
        rng = _range_bp(by_date[d]["range"])
        if wk in seen or not rng:
            continue
        for w, x in by_date[d]["windows"].items():
            lead = (date.fromisoformat(w) - date.fromisoformat(d)).days
            end = (date.fromisoformat(w) + timedelta(days=91)).isoformat()
            if not 60 <= lead <= 120 or not s or end > s[-1][0]:
                continue
            vals = [v for dd, v in s if w <= dd < end]
            if len(vals) < 40:
                continue
            avg = sum(vals) / len(vals) * 100
            pairs_h.append((x.get("Prob: hike", 0) / 100, int(avg > rng[1])))
            pairs_c.append((x.get("Prob: cut", 0) / 100, int(avg < rng[0])))
            seen.add(wk)
            break
    return {"as_of": last, "range": cur["range"], "windows": windows,
            "track": {"kind": "brier", "n": len(pairs_h), "brier_hike": _brier(pairs_h), "brier_cut": _brier(pairs_c),
                      "hikes": sum(o for _, o in pairs_h), "cuts": sum(o for _, o in pairs_c)}}


def _mpd_rows(text: str) -> list[dict]:
    lines = list(csv.reader(io.StringIO(text)))
    head = next((i for i, r in enumerate(lines) if r and r[0] == "market"), None)
    if head is None:
        return []
    keys = lines[head]
    out = []
    for r in lines[head + 1:]:
        if len(r) == len(keys):
            rec = dict(zip(keys, r))
            try:
                m, d, y = rec["idt"].split("/")
                rec["date"] = f"{y}-{int(m):02d}-{int(d):02d}"
            except ValueError:
                continue
            out.append(rec)
    return out


def _f(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _close_on_or_before(series, d: str):
    lo, hi = 0, len(series)
    while lo < hi:
        mid = (lo + hi) // 2
        if series[mid][0] <= d:
            lo = mid + 1
        else:
            hi = mid
    return series[lo - 1] if lo else None


def sp_options(text: str, sp500) -> dict | None:
    """Minneapolis Fed: the S&P 500 in 6 and 12 months as the options market prices it, and how that held up."""
    rows = _mpd_rows(text)
    sp = sorted(sp500)
    out = {}
    for market, months in (("sp6m", 6), ("sp12m", 12)):
        mine = [r for r in rows if r["market"] == market]
        if not mine:
            continue
        last = mine[-1]
        days = int(months * 30.44)
        inside, dec, n = [], [], 0
        for r in mine:
            p10, p90, pdec = _f(r["p10"]), _f(r["p90"]), _f(r["prDec"])
            end = (date.fromisoformat(r["date"]) + timedelta(days=days)).isoformat()
            a, b = _close_on_or_before(sp, r["date"]), _close_on_or_before(sp, end)
            if None in (p10, p90, pdec) or not a or not b or not sp or end > sp[-1][0] or a[0] < sp[0][0] \
                    or (date.fromisoformat(r["date"]) - date.fromisoformat(a[0])).days > 5:
                continue
            ret = math.log(b[1] / a[1])
            inside.append(int(p10 <= ret <= p90))
            dec.append((pdec, int(math.exp(ret) - 1 <= _f(r["lg_change_decr"]) / 100)))
            n += 1
        out[market] = {
            "as_of": last["date"], "months": months,
            "p10": round(math.exp(float(last["p10"])) - 1, 4), "p50": round(math.exp(float(last["p50"])) - 1, 4),
            "p90": round(math.exp(float(last["p90"])) - 1, 4),
            "decline": _f(last["lg_change_decr"]), "p_decline": round(float(last["prDec"]), 4),
            "increase": _f(last["lg_change_incr"]), "p_increase": round(float(last["prInc"]), 4),
            "track": {"kind": "coverage", "n": n, "inside_80": round(sum(inside) / n, 3) if n else None,
                      "brier_decline": _brier(dec), "expected_declines": round(sum(p for p, _ in dec), 1),
                      "declines": sum(o for _, o in dec)}}
    return out or None


def corridor_check(index_rows, vol_rows) -> dict | None:
    """How often the index really ended inside the 68 % and 95 % band that the volatility index implied."""
    idx = sorted(index_rows)
    vol = dict(vol_rows)
    if len(idx) < 100:
        return None
    out = {}
    for h in HORIZONS:
        ratios = []
        for i in range(len(idx) - h):
            d, v = idx[i]
            if d not in vol or vol[d] <= 0:
                continue
            s = vol[d] / 100 / math.sqrt(252) * math.sqrt(h)
            ratios.append(abs(math.log(idx[i + h][1] / v)) / s)
        if ratios:
            n, srt = len(ratios), sorted(ratios)
            q = lambda p: srt[min(n - 1, int(p * n))]
            out[str(h)] = {"n": n, "in68": round(sum(r <= 1.0 for r in ratios) / n, 3),
                           "in95": round(sum(r <= 1.96 for r in ratios) / n, 3),
                           # factor on the band width that would have held exactly 68 % / 95 % of the cases
                           "k68": round(q(0.68) / 1.0, 3), "k95": round(q(0.95) / 1.96, 3)}
    return {"since": idx[0][0], "until": idx[-1][0], "horizons": out} if out else None


# --- long-term expectations (research/erwartungen.json, kept by Claude) --------------------------------

def expectations_path():
    return root() / "research" / "erwartungen.json"


def load_expectations() -> dict:
    p = expectations_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"sources": []}


def expectation_problems(doc: dict) -> list[str]:
    """Each source: house, edition, published (YYYY-MM-DD or YYYY-MM), https url, horizon; each item an asset with
    either value or a range low/high, taken unchanged from the source."""
    out = []
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    for n, s in enumerate(doc.get("sources", []), 1):
        name = s.get("house") or f"Quelle {n}"
        for k in ("house", "edition", "published", "url", "horizon_years"):
            if not s.get(k):
                out.append(f"{name}: {k} fehlt")
        if s.get("url") and not str(s["url"]).startswith("https://"):
            out.append(f"{name}: url muss mit https:// beginnen")
        pub = str(s.get("published", ""))
        try:
            date.fromisoformat(pub if len(pub) == 10 else pub + "-01")
        except ValueError:
            out.append(f"{name}: published ist kein Datum (YYYY-MM-DD oder YYYY-MM)")
        if not s.get("items"):
            out.append(f"{name}: items fehlen")
        for it in s.get("items", []):
            if not it.get("asset") or not (num(it.get("value")) or (num(it.get("low")) and num(it.get("high")))):
                out.append(f"{name}: jeder Eintrag braucht asset und eine Zahl unter value oder low und high")
    return out


# --- the weekly snapshot ------------------------------------------------------------------------------

def folder():
    return root() / "data" / "prognosen"


def latest(up_to: str) -> dict | None:
    files = sorted(p for p in folder().glob("*.json") if p.stem <= up_to)
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def _previous(day: str) -> dict | None:
    files = sorted(p for p in folder().glob("*.json") if p.stem < day)
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def update(day: str) -> tuple[dict, list[str]]:
    """Fetch every source; one that fails is noted and left out."""
    d = date.fromisoformat(day)
    long_ago = (d - timedelta(days=11 * 366)).isoformat()
    snap, missing = {"date": day}, []

    def attempt(key, fn):
        try:
            res = fn()
            if res:
                snap[key] = res
            else:
                missing.append(f"{key}: keine Daten")
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
            missing.append(f"{key}: {type(exc).__name__}: {exc}"[:200])

    usrec = []
    try:
        usrec = fred("USREC", "1959-01-01")
    except OSError as exc:
        missing.append(f"USREC: {exc}")
    attempt("gdpnow", lambda: gdpnow(fred("GDPNOW", "2011-01-01"), fred("A191RL1Q225SBEA", "2011-01-01")))
    attempt("recession_12m", lambda: recession_12m(fred("GS10", "1959-01-01"), fred("TB3MS", "1959-01-01"), usrec))
    attempt("recession_now", lambda: recession_now(fred("RECPROUSM156N", "1967-01-01"), usrec))
    attempt("inflation", lambda: inflation(json.loads(_get(CLEVELAND.format(kind="month"))),
                                           json.loads(_get(CLEVELAND.format(kind="year")))))
    attempt("fed_options", lambda: fed_options(xlsx_rows(_get(ATLANTA, 120), 3), fred("SOFR", "2023-01-01")))
    sp = []
    try:
        sp = fred("SP500", long_ago)
    except OSError as exc:
        missing.append(f"SP500: {exc}")
    attempt("sp_options", lambda: sp_options(_get(MINNEAPOLIS, 120).decode("utf-8", "replace"), sp))
    attempt("corridor_sp500", lambda: corridor_check(sp, fred("VIXCLS", long_ago)))
    attempt("corridor_nasdaq", lambda: corridor_check(fred("NASDAQCOM", long_ago), fred("VXNCLS", long_ago)))
    snap["missing"] = missing
    prev = _previous(day)
    if prev:
        snap["previous"] = {k: prev[k]["value"] for k in ("gdpnow", "recession_12m", "recession_now", "inflation")
                            if isinstance(prev.get(k), dict) and "value" in prev[k]}
        snap["previous_date"] = prev["date"]
    return snap, missing


def save(snap: dict) -> None:
    p = folder() / f"{snap['date']}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(snap, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# --- for the dashboard and the report -------------------------------------------------------------------

def _pct(x: float | None, digits: int = 1, signed: bool = False) -> str:
    if x is None:
        return "–"
    s = f"{x:+.{digits}f}" if signed else f"{x:.{digits}f}"
    return s.replace(".", ",").replace("-", "−") + " %"


MONTHS = ("Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez")


def _ym(ym: str) -> str:
    return f"{MONTHS[int(ym[5:7]) - 1]} {ym[:4]}"


# Zones from the point of view of stocks: (upper bound, zone, plain words); the last bound is None.
SCALES = {
    "gdpnow": {"min": -2, "max": 6, "zones": [(0, "rot", "Wirtschaft schrumpft"), (1.5, "gelb", "schwaches Wachstum"),
                                               (None, "grün", "solides Wachstum")]},
    "recession_12m": {"min": 0, "max": 100, "zones": [(20, "grün", "geringe Rezessionsgefahr"),
                                                      (40, "gelb", "erhöhte Rezessionsgefahr"),
                                                      (None, "rot", "hohe Rezessionsgefahr")]},
    "recession_now": {"min": 0, "max": 100, "zones": [(10, "grün", "keine Rezession erkennbar"),
                                                      (30, "gelb", "erste Rezessionszeichen"),
                                                      (None, "rot", "wahrscheinlich Rezession")]},
    "inflation": {"min": -0.5, "max": 0.8, "zones": [(-0.3, "gelb", "Preise fallen deutlich"),
                                                     (0.25, "grün", "Inflation im üblichen Rahmen"),
                                                     (0.4, "gelb", "Inflation etwas zu hoch"),
                                                     (None, "rot", "Inflation deutlich zu hoch")]},
    "crash": {"min": 0, "max": 30, "zones": [(5, "grün", "Absturzrisiko niedrig"), (12, "gelb", "Absturzrisiko erhöht"),
                                             (None, "rot", "Absturzrisiko hoch")]},
    "hike": {"min": 0, "max": 100, "zones": [(30, "grün", "kaum Zinsdruck"), (70, "gelb", "Zinserhöhung möglich – Gegenwind"),
                                             (None, "rot", "Zinserhöhung erwartet – Gegenwind für Aktien und Anleihen")]},
}


def judge(key: str, value: float | None) -> dict | None:
    sc = SCALES.get(key)
    if not sc or value is None:
        return None
    for bound, zone, words in sc["zones"]:
        if bound is None or value < bound:
            return {"zone": zone, "words": words, "min": sc["min"], "max": sc["max"],
                    "bands": [{"to": b, "zone": z} for b, z, _ in sc["zones"]]}
    return None


def rows(snap: dict | None) -> list[dict]:
    """One row per forecast with a plain-language comment, its source and how well it did so far."""
    if not snap:
        return []
    prev = snap.get("previous") or {}
    out = []

    def add(key, name, value, unit, as_of, comment, track, source, url, change=None):
        out.append({"key": key, "name": name, "value": value, "unit": unit, "as_of": as_of, "comment": comment,
                    "track": track, "source": source, "url": url, "change": change,
                    "previous_date": snap.get("previous_date"), "scale": judge(key, value)})

    g = snap.get("gdpnow")
    if g:
        t = g["track"]
        add("gdpnow", f"US-Wachstum {g['as_of']} (GDPNow)", g["value"], "% auf das Jahr hochgerechnet", g["as_of"],
            "Schätzung der Atlanta Fed aus allen bisher veröffentlichten Daten des Quartals. Über 2 % heißt: "
            "die US-Wirtschaft wächst ordentlich, unter 0 % schrumpft sie.",
            f"Lag seit {t['since']} im Schnitt {_pct(t['mae'], 2).replace(' %', '')} Prozentpunkte neben der "
            f"amtlichen Zahl ({t['n']} Quartale)." if t.get("mae") is not None else "noch keine Vergleichswerte",
            "Atlanta Fed über FRED (GDPNOW)", PAGES["gdpnow"],
            None if "gdpnow" not in prev else round(g["value"] - prev["gdpnow"], 2))
    r = snap.get("recession_12m")
    if r:
        t = r["track"]
        better = t.get("brier") is not None and t.get("brier_base") is not None and t["brier"] < t["brier_base"]
        add("recession_12m", f"Rezession in den USA bis {_ym(r['target'])} (Zinskurve)", r["value"], "%", r["as_of"],
            f"Modell der New Yorker Fed: Je flacher oder inverser die Zinskurve (10 Jahre minus 3 Monate, zuletzt "
            f"{str(r['spread']).replace('.', ',')} Prozentpunkte), desto höher die Gefahr einer Rezession in einem Jahr.",
            f"Seit {_ym(t['since'])} {'besser' if better else 'nicht besser'} als die bloße Grundrate (Brier "
            f"{str(t['brier']).replace('.', ',')} gegenüber {str(t['brier_base']).replace('.', ',')}); bei Werten ab "
            f"30 % folgte in {t['high_hit']} von {t['high_n']} Monaten tatsächlich eine Rezession.",
            "Modell und Koeffizienten der NY Fed, gerechnet aus FRED (GS10, TB3MS)", PAGES["nyfed"],
            None if "recession_12m" not in prev else round(r["value"] - prev["recession_12m"], 1))
    r = snap.get("recession_now")
    if r:
        t = r["track"]
        add("recession_now", f"Rezession in den USA schon jetzt ({_ym(r['as_of'])})", r["value"], "%", r["as_of"],
            "Wahrscheinlichkeit, dass die US-Wirtschaft zu diesem Zeitpunkt bereits in einer Rezession war, "
            "geschätzt aus Beschäftigung, Produktion, Einkommen und Umsätzen. Werte unter 10 % gelten als unauffällig.",
            f"Seit {_ym(t['since'])}: Brier {str(t['brier']).replace('.', ',')} gegenüber "
            f"{str(t['brier_base']).replace('.', ',')} für die bloße Grundrate ({t['n']} Monate)."
            if t.get("brier") is not None else "noch keine Vergleichswerte",
            "Chauvet/Piger über FRED (RECPROUSM156N)", PAGES["chauvet"],
            None if "recession_now" not in prev else round(r["value"] - prev["recession_now"], 1))
    i = snap.get("inflation")
    if i:
        t = i["track"]
        yoy = f" Hochgerechnet auf das Jahr: {_pct(i['yoy'], 1)} zum Vorjahr." if i.get("yoy") is not None else ""
        add("inflation", f"US-Inflation {_ym(i['month'])} (Nowcast)", i["value"], "% zum Vormonat", i["as_of"],
            f"Schätzung der Cleveland Fed für die nächste amtliche Inflationszahl, aus Öl- und Benzinpreisen und "
            f"den Vormonaten.{yoy} Kerninflation ohne Energie und Lebensmittel: {_pct(i.get('core'), 2)}.",
            f"Lag seit {_ym(t['since'])} im Schnitt {str(t['mae']).replace('.', ',')} Prozentpunkte daneben "
            f"(einfach den Vormonat fortschreiben: {str(t['mae_naive']).replace('.', ',')})."
            if t.get("mae") is not None else "noch keine Vergleichswerte",
            "Cleveland Fed, Inflation Nowcasting", PAGES["cleveland"],
            None if "inflation" not in prev else round(i["value"] - prev["inflation"], 2))
    return out


def options_rows(snap: dict | None) -> dict:
    """Zinswege und S&P 500 aus Optionen, für die Tabellen im Dashboard."""
    if not snap:
        return {}
    out = {}
    f = snap.get("fed_options")
    if f:
        t = f["track"]
        out["fed"] = {"as_of": f["as_of"], "range": f["range"].replace("bps", "").replace(" - ", "–") + " Bp",
                      "windows": [{**w, "scale": judge("hike", w["hike"])} for w in f["windows"]],
                      "url": PAGES["atlanta"],
                      "track": (f"Rund drei Monate im Voraus, seit 2023 ({t['n']} Wochen): Brier Erhöhung "
                                f"{str(t['brier_hike']).replace('.', ',')}, Senkung {str(t['brier_cut']).replace('.', ',')}.")
                      if t.get("n") else "noch keine Vergleichswerte"}
    s = snap.get("sp_options")
    if s:
        out["sp500"] = []
        for k in ("sp6m", "sp12m"):
            if k not in s:
                continue
            x, t = s[k], s[k]["track"]
            out["sp500"].append({
                **{kk: x[kk] for kk in ("as_of", "months", "p10", "p50", "p90", "decline", "p_decline", "increase",
                                         "p_increase")},
                "track": (f"Seit {t['n']} Wochen messbar: Der Index landete in {round(t['inside_80'] * 100)} % der Fälle "
                          f"in der 80-%-Spanne (Soll 80 %); Rückgänge um {abs(int(x['decline']))} % oder mehr: "
                          f"erwartet {str(t['expected_declines']).replace('.', ',')}, eingetreten {t['declines']}.")
                if t.get("n") else "noch keine Vergleichswerte", "url": PAGES["minneapolis"],
                "scale": judge("crash", x["p_decline"] * 100)})
    for key, name in (("corridor_sp500", "S&P 500 (VIX)"), ("corridor_nasdaq", "Nasdaq (VXN)")):
        c = snap.get(key)
        if c:
            out.setdefault("corridor", []).append({"index": name, "since": c["since"], "until": c["until"],
                                                   **{f"h{h}": c["horizons"].get(str(h)) for h in HORIZONS}})
    return out


def options_band(snap: dict | None, last_date: str, last: float, dates: list[str]) -> dict | None:
    """The S&P 500 options range (Minneapolis Fed, 6 months, 80 %) drawn over our 3-month horizon.

    Shorter horizons use the square-root-of-time rule on the log percentiles (an approximation, said so on the page);
    the middle line grows in proportion to time."""
    x = ((snap or {}).get("sp_options") or {}).get("sp6m")
    if not x:
        return None
    lo, mid, hi = (math.log(1 + x[k]) for k in ("p10", "p50", "p90"))
    T = 182.6
    out = []
    for d in dates:
        t = (date.fromisoformat(d) - date.fromisoformat(last_date)).days
        if t < 0:
            continue
        f = math.sqrt(t / T)
        out.append({"date": d, "lo80": round(last * math.exp(lo * f), 2), "hi80": round(last * math.exp(hi * f), 2),
                    "mid": round(last * math.exp(mid * t / T), 2)})
    return {"as_of": x["as_of"], "band": out, "p10": x["p10"], "p90": x["p90"], "months": 6}


def _fmt(value: float, unit: str) -> str:
    digits = 1 if unit == "%" else 2
    num = f"{value:.{digits}f}".replace(".", ",").replace("-", "−")
    return f"{num} %" if unit == "%" else f"{num} {unit}"


def lines(snap: dict | None) -> list[str]:
    """Short lines for the Friday report."""
    out = []
    for r in rows(snap):
        ch = f" (Vorwoche {_fmt(r['value'] - r['change'], r['unit'])})" if r.get("change") else ""
        out.append(f"{r['name']}: {_fmt(r['value'], r['unit'])}{ch} – {r['track']}")
    o = options_rows(snap)
    for x in o.get("sp500", []):
        out.append(f"S&P 500 in {x['months']} Monaten laut Optionen (Stand {x['as_of']}): mit 80 % Wahrscheinlichkeit "
                   f"zwischen {_pct(x['p10'] * 100, 1, True)} und {_pct(x['p90'] * 100, 1, True)}; "
                   f"Rückgang um {abs(int(x['decline']))} % oder mehr: {_pct(x['p_decline'] * 100, 1)}")
    if o.get("fed"):
        w = o["fed"]["windows"][:3]
        out.append("Leitzins laut Optionen (Atlanta Fed, Stand " + o["fed"]["as_of"] + "): " + "; ".join(
            f"Zeitraum ab {x['start']}: Erhöhung {_pct(x['hike'], 0)}, Senkung {_pct(x['cut'], 0)}" for x in w))
    for c in o.get("corridor", []):
        h = c.get("h20")
        if h:
            out.append(f"Korridor-Selbsttest {c['index']}: nach 20 Handelstagen im 68-%-Band in {round(h['in68'] * 100)} % "
                       f"der Fälle, im 95-%-Band in {round(h['in95'] * 100)} % (seit {c['since'][:4]})")
    if snap and snap.get("missing"):
        out.append("Nicht abrufbar: " + "; ".join(snap["missing"]))
    return out


def export(day: str) -> dict:
    snap = latest(day)
    exp = load_expectations()
    return {"date": snap["date"] if snap else None, "forecasts": rows(snap), "options": options_rows(snap),
            "expectations": exp.get("sources", []), "missing": (snap or {}).get("missing", [])}
