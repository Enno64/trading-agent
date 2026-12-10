"""Makro-Kompass: a few public data series from FRED, their trend, a phase and a traffic light.

Everything here is worked out by code from the fetched series; Claude only explains the result.
"""
import csv
import io
import json
import urllib.request
from datetime import date, timedelta

from . import macro_text
from .config import root

STALE_DAYS = 120               # older observations are shown, but left out of phase and traffic light
HISTORY_MONTHS = 12            # the temperature is also worked out for each of the past twelve months

# id, name, group, unit, transform ("level" or "yoy" = change against twelve months earlier, in %)
SERIES = [
    ("INDPRO", "US-Industrieproduktion", "Wachstum", "%", "yoy"),
    ("PAYEMS", "US-Beschäftigung (Stellen)", "Wachstum", "%", "yoy"),
    ("UNRATE", "US-Arbeitslosenquote", "Wachstum", "%", "level"),
    ("CPIAUCSL", "US-Inflation (Verbraucherpreise)", "Inflation", "%", "yoy"),
    ("CP0000EZ19M086NEST", "Euroraum-Inflation (HVPI)", "Inflation", "%", "yoy"),
    ("T10YIE", "US-Inflationserwartung 10 Jahre", "Inflation", "%", "level"),
    ("DGS2", "US-Rendite 2 Jahre", "Zinsen", "%", "level"),
    ("DGS10", "US-Rendite 10 Jahre", "Zinsen", "%", "level"),
    ("T10Y2Y", "US-Zinskurve 10 minus 2 Jahre", "Zinsen", "Pp", "level"),
    ("IRLTLT01DEM156N", "Bundesanleihe 10 Jahre", "Zinsen", "%", "level"),
    ("BAMLH0A0HYM2", "Risikoaufschlag US-Hochzinsanleihen", "Stress", "Pp", "level"),
    ("BAMLHE00EHYIOAS", "Risikoaufschlag Euro-Hochzinsanleihen", "Stress", "Pp", "level"),
    ("VIXCLS", "Volatilitätsindex VIX", "Stress", "Punkte", "level"),
    ("DTWEXBGS", "US-Dollar (breiter Index)", "Stress", "Punkte", "level"),
    ("DCOILBRENTEU", "Ölpreis Brent", "Stress", "$", "level"),
    # Europe beyond the euro-area inflation, Bund and spreads (added 10.12.2026 for the region switch)
    ("LRHUTTTTDEM156S", "Arbeitslosenquote Deutschland", "Wachstum", "%", "level"),
    ("LRHUTTTTFRM156S", "Arbeitslosenquote Frankreich", "Wachstum", "%", "level"),
    ("LRHUTTTTITM156S", "Arbeitslosenquote Italien", "Wachstum", "%", "level"),
    ("ECBDFR", "EZB-Einlagenzins", "Zinsen", "%", "level"),
    ("IRLTLT01ITM156N", "Italienische Staatsanleihe 10 Jahre", "Zinsen", "%", "level"),
    ("DEXUSEU", "Euro in US-Dollar", "Stress", "$", "level"),
    # Asia: FRED has no current consumer prices for Japan, China or Korea, so Asia has no inflation group
    ("LRUNTTTTJPM156S", "Arbeitslosenquote Japan", "Wachstum", "%", "level"),
    ("LRUNTTTTKRM156S", "Arbeitslosenquote Südkorea", "Wachstum", "%", "level"),
    ("XTEXVA01CNM667S", "Exporte China", "Wachstum", "%", "yoy"),
    ("XTEXVA01KRM667S", "Exporte Südkorea", "Wachstum", "%", "yoy"),
    ("IRSTCI01JPM156N", "Leitzins Japan (Tagesgeld)", "Zinsen", "%", "level"),
    ("IRLTLT01JPM156N", "Japanische Staatsanleihe 10 Jahre", "Zinsen", "%", "level"),
    ("IRLTLT01KRM156N", "Südkoreanische Staatsanleihe 10 Jahre", "Zinsen", "%", "level"),
    ("DEXJPUS", "Yen je US-Dollar", "Stress", "Yen", "level"),
    ("DEXCHUS", "Yuan je US-Dollar", "Stress", "Yuan", "level"),
]
# Region of each series for the region switch; "Global" series count in every region.
REGIONS = ("US", "EU", "Asien")
REGION = {"CP0000EZ19M086NEST": "EU", "IRLTLT01DEM156N": "EU", "BAMLHE00EHYIOAS": "EU",
          "LRHUTTTTDEM156S": "EU", "LRHUTTTTFRM156S": "EU", "LRHUTTTTITM156S": "EU", "ECBDFR": "EU",
          "IRLTLT01ITM156N": "EU", "DEXUSEU": "EU",
          "LRUNTTTTJPM156S": "Asien", "LRUNTTTTKRM156S": "Asien", "XTEXVA01CNM667S": "Asien",
          "XTEXVA01KRM667S": "Asien", "IRSTCI01JPM156N": "Asien", "IRLTLT01JPM156N": "Asien",
          "IRLTLT01KRM156N": "Asien", "DEXJPUS": "Asien", "DEXCHUS": "Asien",
          "DTWEXBGS": "Global", "DCOILBRENTEU": "Global"}


def region(sid: str) -> str:
    return REGION.get(sid, "US")


def fetch(day: str) -> dict[str, list[tuple[str, float]]]:
    """Observations of the last ~27 months per series; a series that fails is left out."""
    start = (date.fromisoformat(day) - timedelta(days=830)).isoformat()   # 12 months history + yoy + 3 months
    out = {}
    for sid, *_ in SERIES:
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}&coed={day}"
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                text = r.read().decode("utf-8")
        except OSError:
            continue
        rows = []
        for rec in csv.reader(io.StringIO(text)):
            if len(rec) == 2 and rec[0][:2] in ("19", "20"):
                try:
                    rows.append((rec[0], float(rec[1])))
                except ValueError:
                    continue
        if rows:
            out[sid] = rows
    return out


def _at(rows, days_back, latest):
    """Last observation at least `days_back` days before the latest one."""
    limit = (date.fromisoformat(latest) - timedelta(days=days_back)).isoformat()
    older = [r for r in rows if r[0] <= limit]
    return older[-1] if older else None


def _value(rows, sid_transform, as_of):
    """Value as of an observation date: the level, or the change against a year earlier in %."""
    current = [r for r in rows if r[0] <= as_of]
    if not current:
        return None
    d, v = current[-1]
    if sid_transform == "level":
        return v
    base = _at(rows, 360, d)
    return round((v / base[1] - 1) * 100, 2) if base and base[1] else None


def _sign(x, eps):
    return 0 if x is None or abs(x) < eps else (1 if x > 0 else -1)

# --- Makro-Temperatur -------------------------------------------------------------------------
# Each reading is turned into a "badness" b (higher = worse for shares), then mapped onto 0–100:
# lo → 0, green → 33, yellow → 66, hi → 100. 0–33 is green, 34–66 yellow, 67–100 red.
#   neg      b = −value               (growth: less is worse)
#   level    b = value                (spreads, VIX: more is worse)
#   dist:x   b = |value − x|          (inflation: far from target is worse, in both directions)
#   rise3    b = change over 3 months (yields, unemployment: a fast rise is worse)
#   move3    b = |change over 3 months in %|  (dollar, oil: big swings are worse)
SCALES = {
    "INDPRO": ("neg", -4, -1, 0, 3),
    "PAYEMS": ("neg", -3, -1, 0, 2),
    "UNRATE": ("rise3", -0.3, 0.15, 0.4, 1.0),
    "CPIAUCSL": ("dist:2", 0, 0.75, 1.75, 4),
    "CP0000EZ19M086NEST": ("dist:2", 0, 0.75, 1.75, 4),
    "T10YIE": ("dist:2.2", 0, 0.4, 0.8, 1.5),
    "DGS2": ("rise3", -0.5, 0.25, 0.75, 1.5),
    "DGS10": ("rise3", -0.5, 0.25, 0.75, 1.5),
    "T10Y2Y": ("neg", -1.5, -0.25, 0, 1.0),
    "IRLTLT01DEM156N": ("rise3", -0.5, 0.25, 0.75, 1.5),
    "BAMLH0A0HYM2": ("level", 2.5, 4, 6, 9),
    "BAMLHE00EHYIOAS": ("level", 2.5, 4, 6, 9),
    "VIXCLS": ("level", 10, 20, 30, 45),
    "DTWEXBGS": ("move3", 0, 3, 6, 12),
    "DCOILBRENTEU": ("move3", 0, 15, 30, 60),
    "LRHUTTTTDEM156S": ("rise3", -0.3, 0.15, 0.4, 1.0),
    "LRHUTTTTFRM156S": ("rise3", -0.3, 0.15, 0.4, 1.0),
    "LRHUTTTTITM156S": ("rise3", -0.3, 0.15, 0.4, 1.0),
    "ECBDFR": ("rise3", -0.5, 0.25, 0.75, 1.5),
    "IRLTLT01ITM156N": ("rise3", -0.5, 0.25, 0.75, 1.5),
    "DEXUSEU": ("move3", 0, 3, 6, 12),
    "LRUNTTTTJPM156S": ("rise3", -0.3, 0.15, 0.4, 1.0),
    "LRUNTTTTKRM156S": ("rise3", -0.3, 0.15, 0.4, 1.0),
    "XTEXVA01CNM667S": ("neg", -15, -3, 3, 15),
    "XTEXVA01KRM667S": ("neg", -15, -3, 3, 15),
    "IRSTCI01JPM156N": ("rise3", -0.5, 0.25, 0.75, 1.5),
    "IRLTLT01JPM156N": ("rise3", -0.5, 0.25, 0.75, 1.5),
    "IRLTLT01KRM156N": ("rise3", -0.5, 0.25, 0.75, 1.5),
    "DEXJPUS": ("move3", 0, 3, 6, 12),
    "DEXCHUS": ("move3", 0, 2, 4, 8),
}
GROUPS = ("Wachstum", "Inflation", "Zinsen", "Stress")
TREND_STEP = 5                 # a change of at least 5 points counts as better or worse


def _state(rows, transform, as_of):
    """Value, its change over 3 months and the raw level's change in % at the last observation up to as_of."""
    upto = [r for r in rows if r[0] <= as_of]
    if not upto:
        return None
    d, raw = upto[-1]
    if (date.fromisoformat(as_of) - date.fromisoformat(d)).days > STALE_DAYS:
        return None
    v = _value(rows, transform, d)
    m3 = _at(upto, 88, d)
    v3 = _value(rows, transform, m3[0]) if m3 else None
    return {"value": v, "ch3": None if v is None or v3 is None else v - v3,
            "pct3": None if not m3 or not m3[1] else (raw / m3[1] - 1) * 100}


def _score(sid, st):
    if sid not in SCALES or st is None or st["value"] is None:
        return None
    kind, lo, g, y, hi = SCALES[sid]
    if kind == "neg":
        b = -st["value"]
    elif kind == "level":
        b = st["value"]
    elif kind.startswith("dist:"):
        b = abs(st["value"] - float(kind[5:]))
    elif kind == "rise3":
        b = st["ch3"]
    else:
        b = None if st["pct3"] is None else abs(st["pct3"])
    if b is None:
        return None
    if b <= g:
        x = 33 * (b - lo) / (g - lo)
    elif b <= y:
        x = 33 + 33 * (b - g) / (y - g)
    else:
        x = 66 + 34 * (b - y) / (hi - y)
    return round(min(100, max(0, x)))


def zone(score):
    return None if score is None else "grün" if score <= 33 else "gelb" if score <= 66 else "rot"


def trend(now, before):
    if now is None or before is None:
        return None
    return "schlechter" if now - before >= TREND_STEP else "besser" if before - now >= TREND_STEP else "gleich"


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs)) if xs else None


def in_region(sid: str, reg: str | None) -> bool:
    """All series for the global view (reg None); else the region's own series plus the global ones."""
    return reg is None or region(sid) in (reg, "Global")


def temperature(data, as_of, reg: str | None = None) -> dict:
    """Scores per series, per group (mean of its series) and overall (mean of the groups) as of a date;
    with `reg` only the series of that region and the global ones."""
    scores = {sid: _score(sid, _state(data[sid], tr, as_of)) for sid, _, _, _, tr in SERIES
              if data.get(sid) and in_region(sid, reg)}
    groups = {g: _mean(scores.get(sid) for sid, _, grp, _, _ in SERIES if grp == g and in_region(sid, reg))
              for g in GROUPS}
    return {"date": as_of, "temperature": _mean(groups.values()), "groups": groups, "scores": scores}



def compass(day: str, data: dict[str, list[tuple[str, float]]]) -> dict:
    indicators = {}
    for sid, name, group, unit, transform in SERIES:
        rows = data.get(sid)
        if not rows:
            continue
        latest = rows[-1][0]
        now = _value(rows, transform, latest)
        m1, m3 = _at(rows, 28, latest), _at(rows, 88, latest)
        v1 = _value(rows, transform, m1[0]) if m1 else None
        v3 = _value(rows, transform, m3[0]) if m3 else None
        stale = (date.fromisoformat(day) - date.fromisoformat(latest)).days > STALE_DAYS
        indicators[sid] = {
            "id": sid, "name": name, "group": group, "unit": unit, "region": region(sid),
            "basis": "Vorjahr" if transform == "yoy" else "Stand",
            "date": latest, "value": None if now is None else round(now, 2), "stale": stale,
            "change_1m": None if now is None or v1 is None else round(now - v1, 2),
            "change_3m": None if now is None or v3 is None else round(now - v3, 2),
        }

    fresh = {k: v for k, v in indicators.items() if not v["stale"]}

    def ch(sid, key="change_3m"):
        return (fresh.get(sid) or {}).get(key)

    def val(sid):
        return (fresh.get(sid) or {}).get("value")

    growth = _sign(ch("INDPRO"), 0.3) + _sign(ch("PAYEMS"), 0.1) - _sign(ch("UNRATE"), 0.15)
    inflation = _sign(ch("CPIAUCSL"), 0.2) + _sign(ch("CP0000EZ19M086NEST"), 0.2) + _sign(ch("T10YIE"), 0.15)
    g = "steigt" if growth > 0 else "fällt" if growth < 0 else "seitwärts"
    i = "steigt" if inflation > 0 else "fällt" if inflation < 0 else "seitwärts"
    phase = {("steigt", "fällt"): "Aufschwung bei sinkender Inflation",
             ("steigt", "steigt"): "Aufschwung mit steigender Inflation (Reflation)",
             ("fällt", "steigt"): "Abschwung mit steigender Inflation (Stagflationsrisiko)",
             ("fällt", "fällt"): "Abschwung bei sinkender Inflation"}.get((g, i), "keine klare Richtung")

    hy, hy_1m, vix, curve = val("BAMLH0A0HYM2"), ch("BAMLH0A0HYM2", "change_1m"), val("VIXCLS"), val("T10Y2Y")
    reasons, light = [], "grün"
    if (hy_1m or 0) > 0.75 or (vix or 0) > 30 or ((curve or 0) < 0 and (hy or 0) > 5):
        light = "rot"
    elif (hy_1m or 0) > 0.3 or (vix or 0) > 22 or (curve is not None and curve < 0):
        light = "gelb"
    if hy_1m is not None:
        reasons.append(f"Risikoaufschlag US-Hochzins {hy} Pp, 1 Monat {hy_1m:+.2f} Pp")
    if vix is not None:
        reasons.append(f"VIX {vix}")
    if curve is not None:
        reasons.append(f"Zinskurve 10–2 Jahre {curve:+.2f} Pp")
    now = temperature(data, day)
    month_ago = temperature(data, (date.fromisoformat(day) - timedelta(days=30)).isoformat())
    for ind in indicators.values():
        ind["score"], ind["score_1m"] = now["scores"].get(ind["id"]), month_ago["scores"].get(ind["id"])
        ind["zone"], ind["trend"] = zone(ind["score"]), trend(ind["score"], ind["score_1m"])
    history = []
    for k in range(HISTORY_MONTHS, -1, -1):
        t = temperature(data, (date.fromisoformat(day) - timedelta(days=30 * k)).isoformat())
        history.append({"date": t["date"], "temperature": t["temperature"], **t["groups"]})
    groups = [{"group": grp, "score": now["groups"][grp], "score_1m": month_ago["groups"][grp],
               "zone": zone(now["groups"][grp]), "trend": trend(now["groups"][grp], month_ago["groups"][grp])}
              for grp in GROUPS]
    regions = {}
    for reg in REGIONS:
        rn = temperature(data, day, reg)
        rm = temperature(data, (date.fromisoformat(day) - timedelta(days=30)).isoformat(), reg)
        hist = []
        for k in range(HISTORY_MONTHS, -1, -1):
            t = temperature(data, (date.fromisoformat(day) - timedelta(days=30 * k)).isoformat(), reg)
            hist.append({"date": t["date"], "temperature": t["temperature"], **t["groups"]})
        regions[reg] = {"temperature": rn["temperature"], "temperature_1m": rm["temperature"],
                        "temperature_zone": zone(rn["temperature"]),
                        "temperature_trend": trend(rn["temperature"], rm["temperature"]), "history": hist,
                        "groups": [{"group": grp, "score": rn["groups"][grp], "score_1m": rm["groups"][grp],
                                    "zone": zone(rn["groups"][grp]),
                                    "trend": trend(rn["groups"][grp], rm["groups"][grp])} for grp in GROUPS]}
    return macro_text.annotate({"date": day, "phase": phase, "growth": g, "inflation": i, "light": light,
            "temperature": now["temperature"], "temperature_1m": month_ago["temperature"],
            "temperature_zone": zone(now["temperature"]),
            "temperature_trend": trend(now["temperature"], month_ago["temperature"]),
            "groups": groups, "history": history, "regions": regions,
            "light_reasons": reasons, "growth_score": growth, "inflation_score": inflation,
            "indicators": list(indicators.values()), "missing": [s[0] for s in SERIES if s[0] not in indicators],
            "stale": [k for k, v in indicators.items() if v["stale"]]})


def path(day: str):
    return root() / "data" / "macro" / f"{day}.json"


def save(result: dict) -> None:
    p = path(result["date"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def latest(up_to: str) -> dict | None:
    files = sorted(p for p in (root() / "data" / "macro").glob("*.json") if p.stem <= up_to)
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None
