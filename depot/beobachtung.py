"""Sonderbeobachtung: Bitcoin, Gold und Asien. Nur beobachten – nichts davon ist handelbar oder fließt in Käufe ein.

Der Tageslauf holt die Kurse der Wertpapiere unten über den Scalable-Connector (nur midPrice und Zeitstempel) und
schreibt data/beobachtung/kurse/TAG.json. `python -m depot beobachtung TAG` prüft die Datei, holt Bitcoin in US-Dollar
und den Nikkei 225 von FRED und die Polymarket-Märkte zum Bitcoin- und Goldpreis. Alles Weitere rechnet der Code:
Veränderungen, Jahresspanne, Abstand vom Hoch und den Gleichlauf mit dem MSCI World.

Startbestand: data/beobachtung/verlauf/<ISIN>.json, unveränderte Kursverläufe des Connectors (get_security_chart).
"""
import csv
import json
import math
import re
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .config import root

BERLIN = ZoneInfo("Europe/Berlin")
BENCH = "IE00B4L5Y983"                   # iShares Core MSCI World, its closes are stored in data/indices/

WATCH = (
    {"key": "gold", "group": "einzeln", "name": "Gold", "isin": "IE00B4ND3602", "via": "iShares Physical Gold ETC",
     "real": "GCUSD"},
    {"key": "bitcoin", "group": "einzeln", "name": "Bitcoin", "isin": "GB00BLD4ZL17", "via": "CoinShares Physical Bitcoin",
     "real": "BTCUSD"},
    {"key": "japan", "group": "asien", "name": "Japan", "isin": "IE00B4L5YX21", "via": "iShares Core MSCI Japan IMI (Acc)"},
    {"key": "china", "group": "asien", "name": "China", "isin": "IE00BJ5JPG56", "via": "iShares MSCI China (Acc)"},
    {"key": "hongkong", "group": "asien", "name": "Hongkong", "isin": "LU1169827224", "via": "UBS MSCI Hong Kong (Dist)"},
    {"key": "korea", "group": "asien", "name": "Südkorea", "isin": "IE00B5W4TY14", "via": "iShares MSCI Korea (Acc)"},
    {"key": "taiwan", "group": "asien", "name": "Taiwan", "isin": "LU0292109187", "via": "Xtrackers MSCI Taiwan (Acc)"},
)
ISINS = {w["isin"]: w for w in WATCH}
# Sector ETFs of the Trend-Scouting (depot/scouting.py): quoted with the special watch, only watched here
BRANCHE = (
    {"key": "energie", "name": "Energie", "isin": "IE00BM67HM91", "via": "Xtrackers MSCI World Energy (Acc)"},
    {"key": "versorger", "name": "Versorger", "isin": "IE00BM67HQ30", "via": "Xtrackers MSCI World Utilities (Acc)"},
    {"key": "halbleiter", "name": "Halbleiter", "isin": "IE00BMC38736", "via": "VanEck Semiconductor (Acc)"},
    {"key": "cyber", "name": "Cybersecurity", "isin": "IE00BYPLS672", "via": "L&G Cyber Security (Acc)"},
    {"key": "ruestung", "name": "Rüstung", "isin": "IE000YYE6WK5", "via": "VanEck Defense (Acc)"},
    {"key": "ruestung_eu", "name": "Rüstung Europa", "isin": "IE0002Y8CX98", "via": "WisdomTree Europe Defence (Acc)"},
    {"key": "biotech", "name": "Biotech", "isin": "IE00BYXG2H39", "via": "iShares Nasdaq US Biotechnology (Acc)"},
    {"key": "robotik", "name": "Robotik", "isin": "IE00BYZK4552", "via": "iShares Automation & Robotics (Acc)"},
)
# The real prices in US dollars, quoted by the FMP connector; Bitcoin's history also from FRED (Coinbase).
REAL = {"GCUSD": {"label": "Gold-Future (COMEX), US-Dollar je Unze", "unit": "$ je Unze",
                  "fmp": "commodity, commodities-quote", "fred": None},
        "BTCUSD": {"label": "Bitcoin in US-Dollar", "unit": "$", "fmp": "crypto, cryptocurrency-quote",
                   "fred": "CBBTCUSD"}}
IDS = set(ISINS) | set(REAL) | {b["isin"] for b in BRANCHE}
FRED = {"CBBTCUSD": "Bitcoin in US-Dollar (Coinbase, FRED)", "NIKKEI225": "Nikkei 225 (FRED)"}
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"

POLY_API = ("https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=100&order=volumeNum"
            "&ascending=false")
POLY_MIN_VOLUME = 100_000
POLY_DAYS = 120                          # only markets that resolve within about four months
POLY_PER_ASSET = 4
PRICE_WORDS = re.compile(r"\b(price|above|below|hit|reach|close|settle|dip|high|low|between|ath)\b|\$")
ASSET_RE = {"bitcoin": re.compile(r"\b(bitcoin|btc)\b"), "gold": re.compile(r"\bgold\b")}
NOT_GOLD = re.compile(r"golden|goldman|gold medal|medal|goldberg|gold cup|gold coast|gold card")

CORR_DAYS = 91                           # Gleichlauf über etwa drei Monate
MIN_PAIRS = 15
ASIA_NEWS = 6


def folder():
    return root() / "data" / "beobachtung"


def berlin_date(ts) -> str:
    """Calendar day in Berlin of a UTC timestamp like 2026-12-03T21:59:56.000Z or of Unix seconds (FMP)."""
    if isinstance(ts, (int, float)) and not isinstance(ts, bool):
        return datetime.fromtimestamp(ts, BERLIN).date().isoformat()
    t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    return t.astimezone(BERLIN).date().isoformat()


# --- the day's quotes ----------------------------------------------------------------------------

def load_quotes(day: str) -> dict | None:
    p = folder() / "kurse" / f"{day}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def problems(doc: dict, day: str) -> list[str]:
    out = []
    if doc.get("date") != day:
        out.append(f"date muss {day} sein")
    prices = doc.get("prices")
    if not isinstance(prices, dict) or not prices:
        return out + ["prices fehlen"]
    for isin, p in prices.items():
        if isin not in IDS:
            out.append(f"{isin}: nicht in der Beobachtungsliste")
            continue
        if not isinstance(p, dict) or set(p) - {"close", "time"}:
            out.append(f"{isin}: nur close und time erlaubt (keine weiteren Felder aus der Kursabfrage)")
            continue
        c = p.get("close")
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not c > 0:
            out.append(f"{isin}: close muss eine positive Zahl sein")
        if p.get("time"):
            try:
                if berlin_date(p["time"]) != day:
                    out.append(f"{isin}: Kurs ist nicht von {day}")
            except (ValueError, OverflowError, OSError):
                out.append(f"{isin}: time ist kein Zeitstempel")
    return out


# --- current prices between the daily runs (news runs in the morning, at midday and in the afternoon) ---

def load_now(day: str) -> dict | None:
    p = folder() / "aktuell" / f"{day}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def problems_now(doc: dict, day: str) -> list[str]:
    """data/beobachtung/aktuell/TAG.json: FMP price and Unix timestamp of gold and bitcoin, unchanged, from TAG."""
    out = []
    if doc.get("date") != day:
        out.append(f"date muss {day} sein")
    prices = doc.get("prices")
    if not isinstance(prices, dict) or not prices:
        return out + ["prices fehlen"]
    for sym, p in prices.items():
        if sym not in REAL:
            out.append(f"{sym}: erlaubt sind nur {', '.join(REAL)} (echter Preis über FMP)")
            continue
        if not isinstance(p, dict) or set(p) != {"price", "time"}:
            out.append(f"{sym}: genau price und time (FMP price und timestamp, unverändert)")
            continue
        v, ts = p["price"], p["time"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0:
            out.append(f"{sym}: price muss eine positive Zahl sein")
        if isinstance(ts, bool) or not isinstance(ts, (int, float)):
            out.append(f"{sym}: time muss der Unix-timestamp von FMP sein")
            continue
        try:
            if berlin_date(ts) != day:
                out.append(f"{sym}: Kurs ist nicht von {day}")
        except (ValueError, OverflowError, OSError):
            out.append(f"{sym}: time ist kein Zeitstempel")
    return out


def latest_now(symbol: str, after: str) -> dict | None:
    """The newest checked current price of symbol from a day after `after` (the day of the last close)."""
    d = folder() / "aktuell"
    if not d.exists():
        return None
    for f in sorted(d.glob("*.json"), reverse=True):
        if f.stem <= after:
            break
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not isinstance(doc, dict) or problems_now(doc, f.stem):
            continue
        q = doc["prices"].get(symbol)
        if q:
            return {"price": float(q["price"]), "date": f.stem,
                    "time": datetime.fromtimestamp(q["time"], BERLIN).strftime("%H:%M")}
    return None


def now_lines(day: str) -> list[str]:
    """What `python -m depot aktuell TAG` prints: each current price against the last close before TAG."""
    out = []
    for sym, q in (load_now(day) or {}).get("prices", {}).items():
        info = REAL[sym]
        closes = [r for r in history_real(sym, day) if r[0] < day]
        t = datetime.fromtimestamp(q["time"], BERLIN).strftime("%H:%M")
        tail = f", seit Schluss am {closes[-1][0]} {_pct(q['price'] / closes[-1][1] - 1)}" if closes else ""
        out.append(f"{info['label']}: {q['price']:g} {info['unit']} um {t}{tail}")
    return out


# --- history -------------------------------------------------------------------------------------

def history(isin: str, day: str) -> list[tuple[str, float]]:
    """Closes by Berlin day: the stored chart first, the daily quote files win on the same day; nothing after day."""
    by_day: dict[str, float] = {}
    p = folder() / "verlauf" / f"{isin}.json"
    if p.exists():
        doc = json.loads(p.read_text(encoding="utf-8"))
        ref = doc.get("closingReferencePoint")              # the close just before the chart starts
        pts = list(doc.get("dataPoints") or [])
        if pts and str(pts[-1].get("timestampUtc", ""))[11:13] < "20":
            pts = pts[:-1]                                  # taken during the day the chart was fetched: no close
        for pt in ([ref] if isinstance(ref, dict) else []) + pts:
            try:
                d = berlin_date(pt["timestampUtc"])
                v = float(pt["midPrice"])
            except (KeyError, TypeError, ValueError):
                continue
            if d <= day:
                by_day[d] = v
    kdir = folder() / "kurse"
    if kdir.exists():
        for f in sorted(kdir.glob("*.json")):
            if f.stem > day:
                continue
            try:
                q = json.loads(f.read_text(encoding="utf-8")).get("prices", {}).get(isin)
            except json.JSONDecodeError:
                continue
            if isinstance(q, dict) and isinstance(q.get("close"), (int, float)) and q["close"] > 0:
                by_day[f.stem] = float(q["close"])
    return sorted(by_day.items())


def history_real(symbol: str, day: str) -> list[tuple[str, float]]:
    """Real price by day: FRED (Bitcoin) first, the stored FMP history over it, the daily quotes win."""
    by_day: dict[str, float] = {}
    sid = REAL[symbol]["fred"]
    if sid:
        by_day.update(dict(read_fred(sid, day)))
    p = folder() / "verlauf" / f"{symbol}.json"
    if p.exists():
        for d, v in json.loads(p.read_text(encoding="utf-8")).get("rows") or []:
            if d <= day:
                by_day[d] = float(v)
    kdir = folder() / "kurse"
    if kdir.exists():
        for f in sorted(kdir.glob("*.json")):
            if f.stem > day:
                continue
            try:
                q = json.loads(f.read_text(encoding="utf-8")).get("prices", {}).get(symbol)
            except json.JSONDecodeError:
                continue
            if isinstance(q, dict) and isinstance(q.get("close"), (int, float)) and q["close"] > 0:
                by_day[f.stem] = float(q["close"])
    return sorted(by_day.items())


def _at(series: list[tuple[str, float]], d: str):
    """The last point on or before d."""
    found = None
    for k, v in series:
        if k <= d:
            found = (k, v)
        else:
            break
    return found


def change(series, day: str, back_days: int | None = None, since: str | None = None) -> dict | None:
    if not series:
        return None
    last_d, last = series[-1]
    target = since or (date.fromisoformat(day) - timedelta(days=back_days)).isoformat()
    ref = _at(series, target)
    if not ref or ref[0] == last_d:
        return None
    return {"value": round(last / ref[1] - 1, 4), "since": ref[0]}


def changes(series, day: str) -> dict:
    ytd = _at(series, f"{int(day[:4]) - 1}-12-31")    # last close of the previous year
    return {"d1": (round(series[-1][1] / series[-2][1] - 1, 4) if len(series) > 1 else None),
            "w1": change(series, day, 7), "m1": change(series, day, 30), "m3": change(series, day, 91),
            "ytd": ({"value": round(series[-1][1] / ytd[1] - 1, 4), "since": ytd[0]}
                    if ytd and ytd[0] < f"{day[:4]}-01-01" else None),
            "y1": change(series, day, 365)}


def year_range(series, day: str) -> dict | None:
    start = (date.fromisoformat(day) - timedelta(days=365)).isoformat()
    pts = [(d, v) for d, v in series if d >= start]
    if not pts:
        return None
    hi = max(pts, key=lambda x: x[1])
    lo = min(pts, key=lambda x: x[1])
    return {"high": hi[1], "high_date": hi[0], "low": lo[1], "low_date": lo[0],
            "from_high": round(pts[-1][1] / hi[1] - 1, 4), "since": pts[0][0]}


def correlation(a: list[tuple[str, float]], b: list[tuple[str, float]], day: str) -> dict | None:
    """Gleichlauf: correlation of log returns between common days of the last three months (any spacing)."""
    start = (date.fromisoformat(day) - timedelta(days=CORR_DAYS)).isoformat()
    bm = dict(b)
    common = [(d, v, bm[d]) for d, v in a if d >= start and d in bm]
    xs, ys = [], []
    for (d0, a0, b0), (d1, a1, b1) in zip(common, common[1:]):
        xs.append(math.log(a1 / a0))
        ys.append(math.log(b1 / b0))
    n = len(xs)
    if n < MIN_PAIRS:
        return {"value": None, "n": n, "since": common[0][0] if common else None}
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    r = sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else None
    return {"value": round(r, 2) if r is not None else None, "n": n, "since": common[0][0]}


def corr_words(r: float | None) -> str:
    if r is None:
        return "noch zu wenig Daten"
    if r >= 0.6:
        return "läuft stark mit Aktien"
    if r >= 0.3:
        return "läuft eher mit Aktien"
    if r > -0.3:
        return "läuft weitgehend unabhängig von Aktien"
    return "läuft eher gegen Aktien"


def benchmark_series(day: str) -> list[tuple[str, float]]:
    from . import ereignisse
    return [(d, v) for d, v, res in ereignisse.read(BENCH) if res == "täglich" and d <= day]


# --- FRED ----------------------------------------------------------------------------------------

def fred_path(sid: str):
    return folder() / "fred" / f"{sid}.csv"


def read_fred(sid: str, day: str) -> list[tuple[str, float]]:
    p = fred_path(sid)
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return [(r["date"], float(r["value"])) for r in csv.DictReader(f) if r["date"] <= day]


def update_fred(day: str) -> list[str]:
    from .prognosen import fred
    failed = []
    start = (date.fromisoformat(day) - timedelta(days=400)).isoformat()
    for sid in FRED:
        try:
            rows = fred(sid, start)
        except OSError as exc:
            failed.append(f"FRED {sid}: {exc}")
            continue
        if not rows:
            failed.append(f"FRED {sid}: keine Daten")
            continue
        p = fred_path(sid)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["date", "value"])
            for d, v in rows:
                w.writerow([d, f"{v:g}"])
    return failed


# --- Polymarket ----------------------------------------------------------------------------------

def asset_of(question: str) -> str | None:
    q = question.lower()
    if not PRICE_WORDS.search(q):
        return None
    if ASSET_RE["bitcoin"].search(q):
        return "bitcoin"
    if ASSET_RE["gold"].search(q) and not NOT_GOLD.search(q):
        return "gold"
    return None


def pick_markets(raw: list[dict], day: str) -> dict[str, list[dict]]:
    today = date.fromisoformat(day)
    out: dict[str, list[dict]] = {"bitcoin": [], "gold": []}
    seen = set()
    for m in raw:
        try:
            volume = float(m.get("volumeNum") or m.get("volume") or 0)
            outcomes = json.loads(m.get("outcomes") or "[]")
            prices = [float(p) for p in json.loads(m.get("outcomePrices") or "[]")]
            end = date.fromisoformat(str(m.get("endDate") or "")[:10])
        except (TypeError, ValueError):
            continue
        asset = asset_of(m.get("question") or "")
        if (not asset or volume < POLY_MIN_VOLUME or not outcomes or len(outcomes) != len(prices)
                or not today <= end <= today + timedelta(days=POLY_DAYS) or str(m.get("id")) in seen):
            continue
        seen.add(str(m.get("id")))
        slug = (m.get("events") or [{}])[0].get("slug") or m.get("slug") or ""
        out[asset].append({"id": str(m.get("id")), "question": m.get("question"), "outcomes": outcomes,
                           "prices": prices, "volume": round(volume), "end": end.isoformat(),
                           "url": f"https://polymarket.com/event/{slug}" if slug else ""})
    def choose(ms):
        """The most-traded markets whose outcome is still open (5–95 %), then the rest; tails say little."""
        ms = sorted(ms, key=lambda x: -x["volume"])
        open_ = [m for m in ms if 0.05 <= m["prices"][0] <= 0.95]
        return (open_ + [m for m in ms if m not in open_])[:POLY_PER_ASSET]
    return {k: choose(v) for k, v in out.items()}


def fetch_markets(day: str, max_pages: int = 25) -> dict[str, list[dict]]:
    raw = []
    for page in range(max_pages):
        with urllib.request.urlopen(f"{POLY_API}&offset={page * 100}", timeout=30) as r:
            batch = json.loads(r.read().decode("utf-8"))
        raw += batch
        if len(batch) < 100 or float(batch[-1].get("volumeNum") or 0) < POLY_MIN_VOLUME:
            break
    return pick_markets(raw, day)


def save_markets(day: str, markets: dict) -> None:
    p = folder() / "polymarket" / f"{day}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"date": day, "markets": markets}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def latest_markets(day: str) -> dict | None:
    d = folder() / "polymarket"
    files = sorted(p for p in d.glob("*.json") if p.stem <= day) if d.exists() else []
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


# --- Asien: Termine und Meldungen ----------------------------------------------------------------

DATE_RE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")


def asia_dates(day: str, days: int = 45) -> list[dict]:
    """Rows of the table under the heading „Asien-Termine“ in research/termine.md, from day on."""
    p = root() / "research" / "termine.md"
    if not p.exists():
        return []
    until = (date.fromisoformat(day) + timedelta(days=days)).isoformat()
    inside, out = False, []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            inside = "Asien" in line
            continue
        if not inside or not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        found = DATE_RE.findall(cells[0]) if cells else []
        if len(cells) < 2 or not found:
            continue
        dd, mm, yy = found[-1]
        try:
            d = date(int(yy), int(mm), int(dd)).isoformat()
        except ValueError:
            continue
        if day <= d <= until:
            status = cells[-1].split()[0] if cells[-1] else ""
            out.append({"date": d, "title": cells[1][:90],
                        "status": status if status in ("bestätigt", "unbestätigt") else ""})
    return sorted(out, key=lambda x: x["date"])


def asia_news(decision: dict | None) -> list[dict]:
    """Meldungen mit region „Asien“ aus dem neuesten Nachrichtenlauf und dem Tageslauf, neueste zuerst."""
    from . import news
    items = []
    files = sorted(news.folder().glob("*.json")) if news.folder().exists() else []
    if files:
        doc = json.loads(files[-1].read_text(encoding="utf-8"))
        items += [(doc.get("date", files[-1].stem), i) for i in doc.get("items") or []]
    if decision:
        items += [(decision.get("date", ""), i) for i in decision.get("headlines") or []]
    seen, out = set(), []
    for d, it in sorted(items, key=lambda x: (x[0], str((x[1] or {}).get("time") or "")), reverse=True):
        if not isinstance(it, dict) or str(it.get("region") or "") != "Asien":
            continue
        text = str(it.get("text") or "").strip()
        key = text.lower()[:60]
        if not text or key in seen:
            continue
        seen.add(key)
        url = str(it.get("url") or "")
        out.append({"date": d, "time": str(it.get("time") or "")[:5], "text": text[:160],
                    "source": str(it.get("source") or "")[:40], "url": url if url.startswith("https://") else ""})
    return out[:ASIA_NEWS]


# --- for the dashboard and the command -----------------------------------------------------------

def _series_out(series, day: str, days: int) -> list[dict]:
    start = (date.fromisoformat(day) - timedelta(days=days)).isoformat()
    return [{"date": d, "close": v} for d, v in series if d >= start]


def build(day: str, decision: dict | None = None) -> dict:
    bench = benchmark_series(day)
    markets = (latest_markets(day) or {}).get("markets") or {}
    from . import medien                              # videos about the region (Statrys), titles and links only
    out = {"date": day, "assets": [], "asia": {"markets": [], "nikkei": None, "dates": asia_dates(day),
                                                "news": asia_news(decision),
                                                "videos": [{k: x.get(k) for k in ("source", "title", "date", "link", "summary")}
                                                           for x in medien.by_role("Asien", 5)]}, "missing": []}
    for w in WATCH:
        s = history(w["isin"], day)
        if not s:
            out["missing"].append(f"{w['name']}: keine Kurse")
            continue
        row = {"key": w["key"], "name": w["name"], "via": w["via"], "isin": w["isin"], "currency": "EUR",
               "last": s[-1][1], "last_date": s[-1][0], "changes": changes(s, day)}
        if w["group"] == "einzeln":
            corr = correlation(s, bench, day)                 # in euro, like the MSCI World ETF it is compared with
            etp = {"via": w["via"], "isin": w["isin"], "last": s[-1][1], "last_date": s[-1][0], "currency": "EUR",
                   "changes": row["changes"], "range": year_range(s, day), "series": _series_out(s, day, 365)}
            real = history_real(w["real"], day) if w.get("real") else []
            if real:                                          # the real price leads; the security stays below it
                info = REAL[w["real"]]
                row.update({"symbol": w["real"], "label": info["label"], "unit": info["unit"], "currency": "USD",
                            "last": real[-1][1], "last_date": real[-1][0], "changes": changes(real, day),
                            "source": f"FMP ({info['fmp']})" + (", Verlauf auch FRED (Coinbase)" if info["fred"] else ""),
                            "range": year_range(real, day), "series": _series_out(real, day, 365)})
                now = latest_now(w["real"], real[-1][0])      # from a news run after the last close
                if now:
                    now.update({"close": real[-1][1], "close_date": real[-1][0],
                                "since_close": now["price"] / real[-1][1] - 1})
                    row["now"] = now
            else:
                out["missing"].append(f"{w['name']}: kein echter Kurs, Anzeige über das Wertpapier")
                row.update({"range": year_range(s, day), "series": _series_out(s, day, 365)})
            row.update({"etp": etp, "corr": corr, "corr_words": corr_words((corr or {}).get("value")),
                        "polymarket": markets.get(w["key"], [])})
            out["assets"].append(row)
        else:
            row["series"] = _series_out(s, day, 91)
            out["asia"]["markets"].append(row)
    nk = read_fred("NIKKEI225", day)
    if nk:
        out["asia"]["nikkei"] = {"last": nk[-1][1], "date": nk[-1][0], "changes": changes(nk, day),
                                 "source": FRED["NIKKEI225"]}
    return out


def _pct(x) -> str:
    return "–" if x is None else f"{x * 100:+.1f} %".replace(".", ",").replace("-", "−")


def lines(b: dict) -> list[str]:
    out = []
    for a in b["assets"] + b["asia"]["markets"]:
        c = a["changes"]
        extra = f", Gleichlauf mit Aktien {a['corr']['value']} ({a['corr_words']})" if a.get("corr") else ""
        price = f"{a['last']:g} {a['unit']}" if a.get("symbol") else f"{a['last']:g} €"
        name = f"{a['name']} ({a['label']})" if a.get("symbol") else f"{a['name']} ({a['via']})"
        out.append(f"{name}: {price} am {a['last_date']} – Woche {_pct((c['w1'] or {}).get('value'))}, "
                   f"Monat {_pct((c['m1'] or {}).get('value'))}{extra}")
    for a in b["assets"]:
        if a.get("now"):
            n = a["now"]
            out.append(f"{a['name']} aktuell: {n['price']:g} {a['unit']} am {n['date']} um {n['time']}, "
                       f"seit Schluss am {n['close_date']} {_pct(n['since_close'])}")
    nk = b["asia"]["nikkei"]
    if nk:
        out.append(f"Nikkei 225 (FRED): {nk['last']:g} am {nk['date']}, Woche {_pct((nk['changes']['w1'] or {}).get('value'))}")
    for a in b["assets"]:
        for m in a.get("polymarket") or []:
            p = f"{m['prices'][0] * 100:.0f} %" if m["prices"] else "–"
            out.append(f"Polymarket {a['name']}: {m['question']} – {m['outcomes'][0]} {p} (bis {m['end']})")
    return out + [f"Fehlt: {m}" for m in b["missing"]]
