"""Hyperion, the trend scout (Stufe 1: Energie, KI, Cyber; Stufe 2: Rüstung, Biotech, Robotik): measured indicators per
key sector, hypotheses fixed before the data were looked at, an event log, and the relative strength of a sector ETF
against the MSCI World.

Only watched: nothing here changes trading. The lesson of the cyber briefing (09.12.2026) is built in: levels of two
trending series correlate by accident, monthly changes rarely do, and a "lead" found after trying many variants on
24 months is mostly chance. So each sector has one or two hypotheses with a registration date; the code measures them
on the months before (only to place it, never as evidence) and, separately, from registration on. A result counts
from MIN_N pairs on.

Monthly statistics are published with a delay (US industrial production around the middle of the next month, Census
orders near its end). Their hypotheses therefore look at the sector ETF two months later (lag 2), when the number was
already known; Eurostat's EU figures come about two and a half months after the month, hence lag 3. FRED serves the latest revised values, so the look back slightly flatters them.

Data: data/scouting/<indicator>.csv (date,value), fetched by `python -m depot scouting TAG` from public sources;
data/scouting/capex.json written by the Friday run from the FMP connector after the hyperscalers' quarterly figures;
the sector ETFs come with the special watch (depot/beobachtung.py, BRANCHE); events in research/scouting.json.
"""
import csv
import io
import json
import math
import subprocess
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from . import beobachtung, ereignisse
from .config import root

NAME = "Hyperion"                    # after the Titan of watchfulness; watches and measures, decides nothing
LOGO_CID = "hyperion-logo"           # in the Mnemosyne mail only once assets/hyperion-96.png exists

MIN_N = 20                      # pairs before a hypothesis result counts (like the learning loop)
START = "2024-11-01"            # first day fetched for daily series
MACRO_START = "2023-01-01"      # monthly statistics: a year more, for changes against the year before
INDICATORS = {
    "brent": {"name": "Ölpreis Brent", "unit": "$ je Barrel", "freq": "D", "agg": "mean",
              "source": "FRED DCOILBRENTEU (U.S. EIA)"},
    "henryhub": {"name": "Erdgas Henry Hub (USA)", "unit": "$ je MMBtu", "freq": "D", "agg": "mean",
                 "source": "FRED DHHNGSP (U.S. EIA)"},
    "gas_eu": {"name": "Erdgas Europa", "unit": "$ je MMBtu", "freq": "M", "agg": "mean",
               "source": "FRED PNGASEUUSDM (IWF, Monatsmittel)"},
    "gasspeicher": {"name": "Füllstand der EU-Gasspeicher", "unit": "%", "freq": "D", "agg": "last",
                    "source": "AGSI+ (Gas Infrastructure Europe)"},
    "strom_de": {"name": "Strompreis Day-Ahead Deutschland/Luxemburg", "unit": "€ je MWh", "freq": "D", "agg": "mean",
                 "source": "Energy-Charts (Fraunhofer ISE), Day-Ahead-Auktion"},
    "capex": {"name": "Investitionen der Hyperscaler (Microsoft, Alphabet, Amazon, Meta)", "unit": "Mrd. $ je Quartal",
              "freq": "Q", "agg": "sum", "source": "FMP, cashflow-statement capitalExpenditure"},
    "modelle": {"name": "Neue bedeutende KI-Modelle", "unit": "je Monat", "freq": "M", "agg": "sum",
                "source": "Epoch AI, Notable AI Models"},
    "kev": {"name": "Neu aktiv ausgenutzte Schwachstellen", "unit": "je Monat", "freq": "M", "agg": "sum",
            "source": "CISA Known Exploited Vulnerabilities (GitHub cisagov/kev-data)"},
    "ransomware": {"name": "Ransomware-Opfer auf Leak-Seiten", "unit": "je Monat", "freq": "M", "agg": "sum",
                   "source": "ransomware.live"},
    "halbleiter_ip": {"name": "US-Produktion Halbleiter und elektronische Bauteile", "unit": "Index (2017 = 100)",
                      "freq": "M", "agg": "mean", "source": "FRED IPG3344S (Federal Reserve, Industrieproduktion)"},
    "ruest_auftraege": {"name": "US-Auftragseingang Rüstungsgüter", "unit": "Mio. $ je Monat", "freq": "M",
                        "agg": "mean", "source": "FRED ADEFNO (U.S. Census Bureau, saisonbereinigt)"},
    "ruest_produktion": {"name": "US-Produktion Rüstungs- und Raumfahrtgüter", "unit": "Index (2017 = 100)",
                         "freq": "M", "agg": "mean", "source": "FRED IPB52300S (Federal Reserve, Industrieproduktion)"},
    "fda_neu": {"name": "Neue Wirkstoffe: FDA-Erstzulassungen (Typ 1)", "unit": "je Monat", "freq": "M", "agg": "sum",
                "source": "openFDA drugsfda (FDA, CDER)"},
    "studien": {"name": "Neue klinische Studien der Industrie", "unit": "je Monat", "freq": "M", "agg": "sum",
                "source": "ClinicalTrials.gov (interventionell, Hauptsponsor Industrie, erstmals veröffentlicht)"},
    "pharma": {"name": "US-Produktion Pharma und Medizin", "unit": "Index (2017 = 100)", "freq": "M", "agg": "mean",
               "source": "FRED IPG3254S (Federal Reserve, Industrieproduktion)"},
    "zins10": {"name": "Rendite zehnjährige US-Staatsanleihen", "unit": "%", "freq": "D", "agg": "mean",
               "source": "FRED DGS10 (U.S. Treasury)"},
    "kernauftraege": {"name": "US-Aufträge Ausrüstungsgüter (ohne Rüstung und Flugzeuge)", "unit": "Mio. $ je Monat",
                      "freq": "M", "agg": "mean", "source": "FRED NEWORDER (U.S. Census Bureau, saisonbereinigt)"},
    "ruest_eu": {"name": "EU-Produktion Waffen und Munition", "unit": "Index (2021 = 100)", "freq": "M", "agg": "mean",
                 "source": "Eurostat sts_inpr_m, C25.4, EU27, saison- und kalenderbereinigt"},
    "ruest_de": {"name": "Deutsche Produktion Waffen und Munition", "unit": "Index (2021 = 100)", "freq": "M",
                 "agg": "mean", "source": "Eurostat sts_inpr_m, C25.4, Deutschland, saison- und kalenderbereinigt"},
    "ruest_eu_fahrzeuge": {"name": "EU-Produktion militärischer Kampffahrzeuge", "unit": "Index (2021 = 100)",
                           "freq": "M", "agg": "mean",
                           "source": "Eurostat sts_inpr_m, C30.4, EU27, saison- und kalenderbereinigt"},
    "maschinen": {"name": "US-Produktion Maschinenbau", "unit": "Index (2017 = 100)", "freq": "M", "agg": "mean",
                  "source": "FRED IPG333S (Federal Reserve, Industrieproduktion)"},
}
HYPERSCALERS = ("MSFT", "GOOGL", "AMZN", "META")
SECTORS = (
    {"key": "energie", "name": "Energie", "etfs": ["IE00BM67HM91", "IE00BM67HQ30"],
     "stocks": ["FR0000120271", "ES0144580Y14", "DE0007236101", "FR0000121972", "DE0007037129", "IT0003128367",
                "DE000ENAG999"],
     "tailwind": {"brent": 1, "gas_eu": 1, "henryhub": 1, "gasspeicher": -1, "strom_de": 1},
     "values": "TotalEnergies, Iberdrola, RWE, Enel, E.ON, Siemens, Schneider Electric",
     "indicators": ["brent", "gas_eu", "henryhub", "gasspeicher", "strom_de"],
     "hypotheses": [{"id": "energie-brent", "registered": "2026-12-09", "indicator": "brent", "etf": "IE00BM67HM91",
                     "freq": "M", "lag": 1, "sign": 1, "transform": "pct",
                     "text": "Steigt der Ölpreis (Brent) in einem Monat, liegt der Energie-ETF im Folgemonat eher vor dem "
                             "MSCI World."}]},
    {"key": "ki", "name": "KI und Halbleiter", "etfs": ["IE00BMC38736"],
     "stocks": ["US67066G1040", "NL0010273215", "DE0006231004", "US5949181045", "US02079K3059", "US0231351067",
                "DE0007164600", "US8740391003", "US11135F1012", "US30303M1027"],
     "tailwind": {"capex": 1, "halbleiter_ip": 1, "modelle": 1},
     "values": "NVIDIA, ASML, TSMC, Broadcom, Infineon, Microsoft, Alphabet, Amazon, Meta, SAP",
     "indicators": ["capex", "halbleiter_ip", "modelle"],
     "hypotheses": [{"id": "ki-capex", "registered": "2026-12-09", "indicator": "capex", "etf": "IE00BMC38736",
                     "freq": "Q", "lag": 1, "sign": 1, "transform": "yoy_diff",
                     "text": "Wachsen die Investitionen der vier Hyperscaler schneller als im Quartal davor, liegt der "
                             "Halbleiter-ETF im Folgequartal eher vor dem MSCI World."},
                    {"id": "ki-halbleiter", "registered": "2026-12-09", "indicator": "halbleiter_ip", "etf": "IE00BMC38736",
                     "freq": "M", "lag": 2, "sign": 1, "transform": "pct",
                     "text": "Steigt die US-Produktion von Halbleitern und elektronischen Bauteilen in einem Monat, liegt "
                             "der Halbleiter-ETF zwei Monate später (nach der Veröffentlichung) eher vor dem MSCI World."}]},
    {"key": "cyber", "name": "Cybersecurity", "etfs": ["IE00BYPLS672"],
     "stocks": ["US22788C1053", "US6974351057", "US34959E1091", "US98980G1022", "US18915M1071", "IL0010824113",
                "DE0008430026", "DE0008402215", "CH0126881561"],
     "tailwind": {"kev": 1, "ransomware": 1},
     "values": "Cyber-ETF, CrowdStrike, Palo Alto Networks, Fortinet, Zscaler, Cloudflare, Check Point; Münchener Rück, Hannover Rück, Swiss Re",
     "indicators": ["kev", "ransomware"],
     "hypotheses": [{"id": "cyber-kev", "registered": "2026-12-09", "indicator": "kev", "etf": "IE00BYPLS672",
                     "freq": "M", "lag": 1, "sign": 1, "transform": "pct",
                     "text": "Kommen in einem Monat mehr aktiv ausgenutzte Schwachstellen hinzu als im Vormonat, liegt der "
                             "Cyber-ETF im Folgemonat eher vor dem MSCI World."}]},
    {"key": "ruestung", "name": "Rüstung", "etfs": ["IE000YYE6WK5", "IE0002Y8CX98"], "values": "Rheinmetall, Hensoldt, Thales, BAE Systems; Airbus (teilweise)",
     "stocks": ["NL0000235190", "DE0007030009", "DE000HAG0005", "FR0000121329", "GB0002634946"],
     "tailwind": {"ruest_auftraege": 1, "ruest_produktion": 1, "ruest_eu": 1, "ruest_de": 1, "ruest_eu_fahrzeuge": 1},
     "indicators": ["ruest_auftraege", "ruest_produktion", "ruest_eu", "ruest_de", "ruest_eu_fahrzeuge"],
     "hypotheses": [{"id": "ruestung-auftraege", "registered": "2026-12-09", "indicator": "ruest_auftraege",
                     "etf": "IE000YYE6WK5", "freq": "M", "lag": 2, "sign": 1, "transform": "yoy",
                     "text": "Liegen die US-Aufträge für Rüstungsgüter in einem Monat über dem Vorjahresmonat, liegt der "
                             "Rüstungs-ETF zwei Monate später (nach der Veröffentlichung) eher vor dem MSCI World."},
                    {"id": "ruestung-europa", "registered": "2026-12-09", "indicator": "ruest_eu",
                     "etf": "IE0002Y8CX98", "freq": "M", "lag": 3, "sign": 1, "transform": "yoy",
                     "text": "Liegt die EU-Produktion von Waffen und Munition in einem Monat über dem Vorjahresmonat, "
                             "liegt der Europa-Rüstungs-ETF drei Monate später (nach der Veröffentlichung) eher vor dem "
                             "MSCI World."}]},
    {"key": "biotech", "name": "Biotech", "etfs": ["IE00BYXG2H39"], "values": "Novo Nordisk, Vertex, Sanofi",
     "stocks": ["FR0000120578", "DK0062498333", "US92532F1003"],
     "tailwind": {"zins10": -1, "fda_neu": 1, "studien": 1, "pharma": 1},
     "indicators": ["zins10", "fda_neu", "studien", "pharma"],
     "hypotheses": [{"id": "biotech-zins", "registered": "2026-12-09", "indicator": "zins10", "etf": "IE00BYXG2H39",
                     "freq": "M", "lag": 1, "sign": -1, "transform": "diff",
                     "text": "Sinkt die Rendite zehnjähriger US-Staatsanleihen im Monatsmittel, liegt der Biotech-ETF im "
                             "Folgemonat eher vor dem MSCI World."}]},
    {"key": "robotik", "name": "Robotik", "etfs": ["IE00BYZK4552"],
     "stocks": ["DE0007236101", "FR0000121972", "DE0006231004", "US67066G1040", "CH0012221716", "JP3802400006",
                "US46120E6023"],
     "tailwind": {"kernauftraege": 1, "maschinen": 1},
     "values": "ABB, Fanuc, Intuitive Surgical, Siemens, Schneider Electric, Infineon, NVIDIA",
     "indicators": ["kernauftraege", "maschinen"],
     "hypotheses": [{"id": "robotik-auftraege", "registered": "2026-12-09", "indicator": "kernauftraege",
                     "etf": "IE00BYZK4552", "freq": "M", "lag": 2, "sign": 1, "transform": "pct",
                     "text": "Steigen die US-Aufträge für Ausrüstungsgüter (ohne Rüstung und Flugzeuge) in einem Monat, "
                             "liegt der Robotik-ETF zwei Monate später (nach der Veröffentlichung) eher vor dem MSCI World."}]},
)
SECTOR_KEYS = tuple(s["key"] for s in SECTORS)

FRED_SERIES = {"brent": "DCOILBRENTEU", "henryhub": "DHHNGSP", "gas_eu": "PNGASEUUSDM", "zins10": "DGS10",
               "halbleiter_ip": "IPG3344S", "ruest_auftraege": "ADEFNO", "ruest_produktion": "IPB52300S",
               "kernauftraege": "NEWORDER", "maschinen": "IPG333S", "pharma": "IPG3254S"}
FRED_MONTHLY = {"halbleiter_ip", "ruest_auftraege", "ruest_produktion", "kernauftraege", "maschinen", "pharma"}
ENERGY_CHARTS = "https://api.energy-charts.info/price?bzn=DE-LU&start={start}&end={end}"
AGSI = "https://agsi.gie.eu/api?type=eu&from={start}&to={end}&size=300&page={page}"
KEV = "https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json"
RANSOMWARE = "https://api.ransomware.live/v2/victims/{year}/{month:02d}"
EPOCH = "https://epoch.ai/data/notable_ai_models.csv"
FDA = ("https://api.fda.gov/drug/drugsfda.json?search=submissions.submission_class_code:%22TYPE+1%22+AND+"
       "submissions.submission_status_date:[{start}+TO+{end}]&limit=1000&skip={skip}")
TRIALS = ("https://clinicaltrials.gov/api/v2/studies?query.term=AREA%5BStudyFirstPostDate%5DRANGE%5B{start},{end}%5D"
          "%20AND%20AREA%5BStudyType%5DINTERVENTIONAL%20AND%20AREA%5BLeadSponsorClass%5DINDUSTRY"
          "&countTotal=true&pageSize=1&fields=NCTId")
EUROSTAT = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/sts_inpr_m?format=JSON&lang=en"
            "&sinceTimePeriod={start}&geo={geo}&nace_r2={nace}&s_adj=SCA&unit=I21")
EUROSTAT_SERIES = {"ruest_eu": ("EU27_2020", "C254"), "ruest_de": ("DE", "C254"),
                   "ruest_eu_fahrzeuge": ("EU27_2020", "C304")}


def folder():
    return root() / "data" / "scouting"


# --- stored series ---------------------------------------------------------------------------------

def read(key: str) -> list[tuple[str, float]]:
    p = folder() / f"{key}.csv"
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return sorted((r["date"], float(r["value"])) for r in csv.DictReader(f) if r.get("value") not in (None, ""))


def write(key: str, rows) -> None:
    p = folder() / f"{key}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "value"])
        for d, v in sorted(dict(rows).items()):
            w.writerow([d, f"{v:g}"])


def merge(key: str, rows) -> None:
    old = dict(read(key))
    old.update(dict(rows))
    write(key, old.items())


# --- fetching (network) ----------------------------------------------------------------------------

def _get(url: str, timeout: int = 60) -> bytes:
    """One polite request; on 429 (too many requests) wait once and try again."""
    req = urllib.request.Request(url, headers={"User-Agent": "metis-trading-agent/1 (Forschung, privat)"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == 2:
                raise
            time.sleep(30)
    raise OSError("unreachable")


def _curl(url: str, timeout: int = 60) -> bytes:
    """openFDA and ClinicalTrials.gov refuse Python's HTTP client (403) but answer curl; the user agreed on 09.12.2026
    to fetch these two with curl, which names itself as curl. The openFDA key comes from the environment's proxy."""
    out = subprocess.run(["curl", "-g", "-sS", "--fail", "--max-time", str(timeout), url], capture_output=True)
    if out.returncode:
        raise OSError((out.stderr.decode("utf-8", "replace").strip() or f"curl {out.returncode}")[:200])
    return out.stdout


def _months(start: str, end: str) -> list[tuple[int, int]]:
    y, m = int(start[:4]), int(start[5:7])
    out = []
    while (y, m) <= (int(end[:4]), int(end[5:7])):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def fetch_fred(day: str) -> list[str]:
    from .prognosen import fred
    notes = []
    for key, sid in FRED_SERIES.items():
        try:
            rows = fred(sid, MACRO_START if key in FRED_MONTHLY else START)
        except OSError as exc:
            notes.append(f"FRED {sid}: {exc}")
            continue
        if rows:
            merge(key, [(d, v) for d, v in rows if d <= day])
        else:
            notes.append(f"FRED {sid}: keine Daten")
    return notes


def daily_means(unix, values) -> dict[str, float]:
    """Mean of all values per Berlin day (Energy-Charts gives quarter-hours)."""
    sums: dict[str, list[float]] = {}
    for t, v in zip(unix, values):
        if v is None:
            continue
        sums.setdefault(beobachtung.berlin_date(t), []).append(float(v))
    return {d: round(sum(vs) / len(vs), 2) for d, vs in sums.items()}


def fetch_power(day: str) -> list[str]:
    have = read("strom_de")
    start = date.fromisoformat(have[-1][0]) - timedelta(days=3) if have else date.fromisoformat(START)
    end, got = date.fromisoformat(day), {}
    while start <= end:
        stop = min(start + timedelta(days=89), end)
        try:
            doc = json.loads(_get(ENERGY_CHARTS.format(start=start.isoformat(), end=stop.isoformat())))
        except (OSError, ValueError) as exc:
            return [f"Energy-Charts: {exc}"]
        got.update(daily_means(doc.get("unix_seconds") or [], doc.get("price") or []))
        start = stop + timedelta(days=1)
        time.sleep(3)                                     # the service limits requests per minute
    merge("strom_de", [(d, v) for d, v in got.items() if d <= day])
    return []


def fetch_storage(day: str) -> list[str]:
    have = read("gasspeicher")
    start = (date.fromisoformat(have[-1][0]) - timedelta(days=7)).isoformat() if have else START
    got, page = {}, 1
    while True:
        try:
            doc = json.loads(_get(AGSI.format(start=start, end=day, page=page)))
        except (OSError, ValueError) as exc:
            return [f"AGSI+: {exc} (Schlüssel in der Umgebung hinterlegt?)"]
        for r in doc.get("data") or []:
            try:
                got[r["gasDayStart"]] = float(r["full"])
            except (KeyError, TypeError, ValueError):
                continue
        if page >= int(doc.get("last_page") or 1):
            break
        page += 1
    merge("gasspeicher", got.items())
    return []


def kev_counts(doc: dict) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in doc.get("vulnerabilities") or []:
        m = str(v.get("dateAdded") or "")[:7]
        if len(m) == 7:
            out[m] = out.get(m, 0) + 1
    return out


def fetch_kev(day: str) -> list[str]:
    try:
        counts = kev_counts(json.loads(_get(KEV)))
    except (OSError, ValueError) as exc:
        return [f"CISA KEV: {exc}"]
    write("kev", [(m, n) for m, n in counts.items() if m >= START[:7] and m <= day[:7]])
    return []


def fetch_ransomware(day: str) -> list[str]:
    """Counts only, per month: the victims' names stay out of the repo."""
    have = dict(read("ransomware"))
    months = _months(START, day)
    todo = [ym for ym in months if f"{ym[0]}-{ym[1]:02d}" not in have] + months[-2:]
    got = {}
    for y, m in dict.fromkeys(todo):
        try:
            got[f"{y}-{m:02d}"] = len(json.loads(_get(RANSOMWARE.format(year=y, month=m), timeout=120)))
        except (OSError, ValueError, TypeError) as exc:
            return [f"ransomware.live {y}-{m:02d}: {exc}"]
    merge("ransomware", got.items())
    return []


def epoch_counts(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in csv.DictReader(io.StringIO(text)):
        m = str(r.get("Publication date") or "")[:7]
        if len(m) == 7:
            out[m] = out.get(m, 0) + 1
    return out


def fetch_models(day: str) -> list[str]:
    try:
        counts = epoch_counts(_get(EPOCH, timeout=120).decode("utf-8"))
    except (OSError, ValueError) as exc:
        return [f"Epoch AI: {exc}"]
    write("modelle", [(m, n) for m, n in counts.items() if START[:7] <= m <= day[:7]])
    return []


def fda_counts(docs) -> dict[str, int]:
    """First approvals of new molecular entities (class "TYPE 1", original application, approved) per month."""
    seen: dict[str, str] = {}
    for doc in docs:
        for r in doc.get("results") or []:
            for s in r.get("submissions") or []:
                d = str(s.get("submission_status_date") or "")
                if (s.get("submission_type") == "ORIG" and s.get("submission_status") == "AP"
                        and s.get("submission_class_code") == "TYPE 1" and len(d) == 8):
                    seen[r.get("application_number")] = f"{d[:4]}-{d[4:6]}"
    out: dict[str, int] = {}
    for m in seen.values():
        out[m] = out.get(m, 0) + 1
    return out


def fetch_fda(day: str) -> list[str]:
    docs, skip = [], 0
    while True:
        try:
            doc = json.loads(_curl(FDA.format(start=START.replace("-", ""), end=day.replace("-", ""), skip=skip)))
        except (OSError, ValueError) as exc:
            return [f"openFDA: {exc}"]
        docs.append(doc)
        total = int(((doc.get("meta") or {}).get("results") or {}).get("total") or 0)
        skip += 1000
        if skip >= total:
            break
    write("fda_neu", [(m, n) for m, n in fda_counts(docs).items() if START[:7] <= m <= day[:7]])
    return []


def fetch_trials(day: str) -> list[str]:
    """New industry-sponsored interventional studies per month: missing months and the last two again."""
    have = dict(read("studien"))
    months = _months(START, day)
    todo = [ym for ym in months if f"{ym[0]}-{ym[1]:02d}" not in have] + months[-2:]
    got = {}
    for y, m in dict.fromkeys(todo):
        last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).isoformat()
        try:
            doc = json.loads(_curl(TRIALS.format(start=f"{y}-{m:02d}-01", end=min(last, day))))
            got[f"{y}-{m:02d}"] = int(doc["totalCount"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return [f"ClinicalTrials.gov {y}-{m:02d}: {exc}"]
        time.sleep(0.5)
    merge("studien", got.items())
    return []


def eurostat_rows(doc: dict) -> list[tuple[str, float]]:
    """Monthly values of a JSON-stat answer that holds one series (every other dimension has a single entry)."""
    index = ((doc.get("dimension") or {}).get("time") or {}).get("category", {}).get("index") or {}
    values = doc.get("value") or {}
    return sorted((t, float(values[str(i)])) for t, i in index.items() if str(i) in values)


def fetch_eurostat(day: str) -> list[str]:
    notes = []
    for key, (geo, nace) in EUROSTAT_SERIES.items():
        try:
            rows = eurostat_rows(json.loads(_get(EUROSTAT.format(start=MACRO_START[:7], geo=geo, nace=nace))))
        except (OSError, ValueError) as exc:
            notes.append(f"Eurostat {nace} {geo}: {exc}")
            continue
        if rows:
            write(key, [(t, v) for t, v in rows if t <= day[:7]])
        else:
            notes.append(f"Eurostat {nace} {geo}: keine Daten")
    return notes


def fetch_all(day: str) -> list[str]:
    notes = []
    for f in (fetch_fred, fetch_power, fetch_storage, fetch_kev, fetch_ransomware, fetch_models, fetch_eurostat,
              fetch_fda, fetch_trials):
        notes += f(day)
    return notes


# --- capex from the FMP connector (written by the run) ---------------------------------------------

def capex_path():
    return folder() / "capex.json"


def capex_problems(doc: dict) -> list[str]:
    out = []
    if not str(doc.get("source") or "").startswith("FMP"):
        out.append("source muss mit FMP beginnen (Wert unverändert aus dem Connector)")
    for n, r in enumerate(doc.get("rows") or [], 1):
        if r.get("symbol") not in HYPERSCALERS:
            out.append(f"Zeile {n}: symbol nur {', '.join(HYPERSCALERS)}")
        try:
            date.fromisoformat(str(r.get("date")))
        except ValueError:
            out.append(f"Zeile {n}: date (Quartalsende) fehlt")
        v = r.get("capitalExpenditure")
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            out.append(f"Zeile {n}: capitalExpenditure muss die Zahl aus FMP sein")
    return out


def quarter(d: str) -> str:
    return f"{d[:4]}-Q{(int(d[5:7]) - 1) // 3 + 1}"


def capex_series() -> list[tuple[str, float]]:
    """Total capital expenditure of the four hyperscalers per calendar quarter, in billion dollars (complete quarters only)."""
    p = capex_path()
    if not p.exists():
        return []
    doc = json.loads(p.read_text(encoding="utf-8"))
    if capex_problems(doc):
        return []
    by_q: dict[str, dict[str, float]] = {}
    for r in doc.get("rows") or []:
        by_q.setdefault(quarter(r["date"]), {})[r["symbol"]] = abs(float(r["capitalExpenditure"]))
    return sorted((q, round(sum(v.values()) / 1e9, 2)) for q, v in by_q.items() if len(v) == len(HYPERSCALERS))


# --- periods and changes ---------------------------------------------------------------------------

def period(d: str, freq: str) -> str:
    return quarter(d) if freq == "Q" else d[:7]


def next_period(p: str, k: int = 1) -> str:
    if "Q" in p:
        y, q = int(p[:4]), int(p[-1])
        n = (y * 4 + q - 1) + k
        return f"{n // 4}-Q{n % 4 + 1}"
    y, m = int(p[:4]), int(p[5:7])
    n = y * 12 + m - 1 + k
    return f"{n // 12}-{n % 12 + 1:02d}"


def aggregate(rows, freq: str, agg: str) -> list[tuple[str, float]]:
    """Daily (or already monthly) values to one value per month or quarter."""
    buckets: dict[str, list[float]] = {}
    for d, v in rows:
        buckets.setdefault(period(d if len(d) >= 10 else d + "-01", freq), []).append(v)
    out = []
    for p, vs in sorted(buckets.items()):
        out.append((p, round(sum(vs) / len(vs), 4) if agg == "mean" else vs[-1] if agg == "last" else round(sum(vs), 4)))
    return out


def series_of(key: str) -> list[tuple[str, float]]:
    return capex_series() if key == "capex" else read(key)


def indicator_periods(key: str, freq: str, day: str | None = None) -> list[tuple[str, float]]:
    """One value per period; counts of the current, unfinished month (or quarter) are left out."""
    info = INDICATORS[key]
    rows = series_of(key)
    if key == "capex":
        return rows if freq == "Q" else []
    out = aggregate(rows, freq, info["agg"])
    if day and info["agg"] == "sum":
        out = [(p, v) for p, v in out if p < period(day, freq)]
    return out


def transformed(values: list[tuple[str, float]], how: str) -> dict[str, float]:
    """pct: change against the period before; diff: the same as a difference (for rates); yoy: change against the
    same period a year before; yoy_diff: change of that growth against the period before."""
    vals = dict(values)
    out = {}
    if how in ("pct", "diff"):
        for p, v in values:
            prev = vals.get(next_period(p, -1))
            if prev is not None and (how == "diff" or prev):
                out[p] = v - prev if how == "diff" else v / prev - 1
    elif how == "yoy":
        step = 4 if values and "Q" in values[0][0] else 12
        for p, v in values:
            prev = vals.get(next_period(p, -step))
            if prev:
                out[p] = v / prev - 1
    else:
        step = 4 if values and "Q" in values[0][0] else 12
        yoy = {p: v / vals[next_period(p, -step)] - 1 for p, v in values if vals.get(next_period(p, -step))}
        for p, g in yoy.items():
            if next_period(p, -1) in yoy:
                out[p] = g - yoy[next_period(p, -1)]
    return out


def etf_series(isin: str, day: str) -> list[tuple[str, float]]:
    return beobachtung.history(isin, day)


def bench_series(day: str) -> list[tuple[str, float]]:
    return [(d, v) for d, v, _ in ereignisse.read(beobachtung.BENCH) if d <= day]


def period_returns(series, freq: str) -> dict[str, float]:
    """Return of each full period, from the last value of the period before to its own last value."""
    last: dict[str, float] = {}
    for d, v in series:
        last[period(d, freq)] = v
    return {p: v / last[next_period(p, -1)] - 1 for p, v in last.items() if next_period(p, -1) in last}


def excess(isin: str, day: str, freq: str) -> dict[str, float]:
    """Sector ETF against the MSCI World per period; the current, unfinished period is left out."""
    e, b = period_returns(etf_series(isin, day), freq), period_returns(bench_series(day), freq)
    cur = period(day, freq)
    return {p: round(e[p] - b[p], 5) for p in e if p in b and p != cur}


def pearson(xs, ys) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy), 2) if sx and sy else None


def evaluate(h: dict, day: str) -> dict:
    """The hypothesis on the periods before its registration (only to place it) and from registration on."""
    freq = h.get("freq") or ("Q" if h["transform"] == "yoy_diff" else "M")
    chg = transformed(indicator_periods(h["indicator"], freq, day), h["transform"])
    exc = excess(h["etf"], day, freq)
    reg = period(h["registered"], freq)
    out = {}
    for name, keep in (("rueckblick", lambda p: p < reg), ("seit_start", lambda p: p >= reg)):
        pairs = [(p, chg[p], exc[next_period(p, h["lag"])]) for p in sorted(chg)
                 if keep(p) and next_period(p, h["lag"]) in exc and chg[p] != 0 and exc[next_period(p, h["lag"])] != 0]
        agree = sum(1 for _, x, y in pairs if ((x > 0) == (y > 0)) == (h["sign"] > 0))
        out[name] = {"n": len(pairs), "agree": agree, "r": pearson([x for _, x, _ in pairs], [y for _, _, y in pairs]),
                     "enough": len(pairs) >= MIN_N, "from": pairs[0][0] if pairs else None,
                     "to": pairs[-1][0] if pairs else None}
    return out


# --- events ----------------------------------------------------------------------------------------

def catalog_path():
    return root() / "research" / "scouting.json"


def load_catalog() -> dict:
    p = catalog_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def load_events() -> list[dict]:
    return load_catalog().get("events", [])


def load_suggestions() -> list[dict]:
    return load_catalog().get("suggestions", [])


def suggestion_problems(items: list[dict], universe: set[str] = frozenset()) -> list[str]:
    """Stocks outside the universe that Hyperion suggests for a sector: never traded, the user decides.

    Once the user takes one into the universe, the entry stays with `accepted` (date) so the record survives."""
    out, seen = [], set()
    for n, x in enumerate(items, 1):
        name = x.get("name") or f"Vorschlag {n}"
        isin = str(x.get("isin") or "")
        if len(isin) != 12 or not isin[:2].isalpha():
            out.append(f"{name}: isin fehlt oder ist keine ISIN")
        elif (x.get("sector"), isin) in seen:
            out.append(f"{name}: doppelt im selben Bereich")
        seen.add((x.get("sector"), isin))
        if x.get("accepted"):
            try:
                date.fromisoformat(str(x.get("accepted")))
            except ValueError:
                out.append(f"{name}: accepted ist kein Datum")
            if universe and isin not in universe:
                out.append(f"{name}: als aufgenommen markiert, steht aber nicht im Universum")
        elif isin in universe:
            out.append(f"{name}: steht schon im Universum – mit accepted (Datum) als aufgenommen markieren")
        if x.get("sector") not in SECTOR_KEYS:
            out.append(f"{name}: sector – erlaubt: {', '.join(SECTOR_KEYS)}")
        if not str(x.get("reason") or "").strip() or len(str(x.get("reason"))) > 160:
            out.append(f"{name}: reason fehlt oder ist länger als 160 Zeichen")
        try:
            date.fromisoformat(str(x.get("added")))
        except ValueError:
            out.append(f"{name}: added ist kein Datum")
    return out


def watchlist_levels() -> dict[str, str]:
    """Stage of each stock in research/watchlist.md: the section heading above its row."""
    p = root() / "research" / "watchlist.md"
    if not p.exists():
        return {}
    out, level = {}, None
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            head = line[3:].strip()
            level = head if head in ("Kandidat", "Beobachten", "Kein Kandidat") else None
        elif level and line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) > 1 and len(cells[1]) == 12 and cells[1][:2].isalpha():
                out[cells[1]] = level
    return out


def problems(events: list[dict]) -> list[str]:
    out, ids = [], set()
    for n, e in enumerate(events, 1):
        name = e.get("id") or f"Ereignis {n}"
        if not e.get("id"):
            out.append(f"{name}: id fehlt")
        elif e["id"] in ids:
            out.append(f"{name}: id doppelt")
        ids.add(e.get("id"))
        try:
            date.fromisoformat(str(e.get("date")))
        except ValueError:
            out.append(f"{name}: date ist kein Datum (YYYY-MM-DD)")
        if e.get("sector") not in SECTOR_KEYS:
            out.append(f"{name}: sector – erlaubt: {', '.join(SECTOR_KEYS)}")
        if not str(e.get("title") or "").strip() or len(str(e.get("title"))) > 45:
            out.append(f"{name}: title fehlt oder ist länger als 45 Zeichen")
        if not str(e.get("url") or "").startswith("https://"):
            out.append(f"{name}: url muss die Quelle mit https:// sein")
        if not str(e.get("note") or "").strip():
            out.append(f"{name}: note fehlt")
    return out


def reaction(isin: str, d: str, day: str) -> dict:
    """Sector ETF against the MSCI World from the last close before d to about 5 and 20 trading days later."""
    e, b = etf_series(isin, day), bench_series(day)
    out = {}
    base_e = next((v for k, v in reversed(e) if k < d), None)
    base_b = next((v for k, v in reversed(b) if k < d), None)
    for k in (5, 20):
        t = ereignisse.bdays_after(d, k)
        if t > day or base_e is None or base_b is None:
            out[f"e{k}"] = None
            continue
        ve, vb = beobachtung._at(e, t), beobachtung._at(b, t)
        out[f"e{k}"] = round((ve[1] / base_e - 1) - (vb[1] / base_b - 1), 4) if ve and vb and ve[0] >= d else None
    return out


# --- everything the dashboard and the review show --------------------------------------------------

def _rel(isin: str, day: str) -> dict:
    """Relative strength of a sector ETF: its change minus the MSCI World's over about 1, 3 and 6 months."""
    e, b = etf_series(isin, day), bench_series(day)
    out = {"last": e[-1][1] if e else None, "last_date": e[-1][0] if e else None}
    for name, back in (("m1", 30), ("m3", 91), ("m6", 182)):
        ce, cb = beobachtung.change(e, day, back), beobachtung.change(b, day, back)
        out[name] = round(ce["value"] - cb["value"], 4) if ce and cb else None
    out["series"] = [{"date": d, "close": v} for d, v in e if d >= (date.fromisoformat(day) - timedelta(days=365)).isoformat()]
    return out


def _indicator(key: str, day: str) -> dict:
    info = INDICATORS[key]
    rows = series_of(key)
    freq = "Q" if key == "capex" else "M"
    per = indicator_periods(key, freq, day)
    last = rows[-1] if rows else None
    p_last = per[-1][0] if per else None
    pp = info["unit"] == "%"                     # a share: change in percentage points, not percent
    prev = dict(per).get(next_period(p_last, -1)) if p_last else None
    change = None
    if p_last and prev is not None:
        change = round(per[-1][1] - prev, 2) if pp else (round(per[-1][1] / prev - 1, 4) if prev else None)
    return {"key": key, **{k: info[k] for k in ("name", "unit", "source")},
            "last": last[1] if last else None, "last_date": last[0] if last else None,
            "period": p_last, "period_value": per[-1][1] if per else None, "running": p_last == period(day, freq),
            "change": change, "change_kind": "pp" if pp else "pct",
            "history": [{"period": p, "value": v} for p, v in per[-24:]]}


# --- Rückenwind: how much a sector currently has going for it (only watched, never a buy signal) ------------------

def _yoy_direction(key: str, day: str) -> int | None:
    """Sign of the latest value against the same period a year before (or, without it, the period before)."""
    freq = "Q" if key == "capex" else "M"
    per = indicator_periods(key, freq, day)
    if not per:
        return None
    vals = dict(per)
    p, v = per[-1]
    prev = vals.get(next_period(p, -(4 if freq == "Q" else 12)))
    if prev is None:
        prev = vals.get(next_period(p, -1))
    if prev is None or v == prev:
        return None if prev is None else 0
    return 1 if v > prev else -1


def tailwind(s: dict, etfs: list[dict], day: str) -> dict:
    """0–100 from two parts, each 0–100: the sector ETF's trend against the MSCI World (3 and 6 months; +20 points
    of excess return is 100, −20 is 0) and the share of the sector's data that moved its way against the year before
    (the direction counted as tailwind is an assumption, set per indicator in SECTORS). Below 40 headwind, above 60
    tailwind. Whether it means anything is measured from 11.12.2026 on (tailwind_track)."""
    parts = []
    e = next((x for x in etfs if x.get("m3") is not None or x.get("m6") is not None), None)
    if e:
        xs = [x for x in (e.get("m3"), e.get("m6")) if x is not None]
        trend = sum(xs) / len(xs)
        parts.append({"key": "kurs", "name": "Kurstrend gegen MSCI World (3 und 6 Monate)",
                      "value": round(max(0.0, min(100.0, 50 + trend * 250))), "detail": f"{_pct(trend)} im Mittel"})
    dirs = [(k, _yoy_direction(k, day)) for k in s.get("tailwind", {})]
    dirs = [(k, d) for k, d in dirs if d is not None]
    if dirs:
        good = sum(1 for k, d in dirs if d * s["tailwind"][k] > 0)
        parts.append({"key": "daten", "name": "Branchendaten im Vorjahresvergleich",
                      "value": round(100 * good / len(dirs)), "detail": f"{good} von {len(dirs)} günstig"})
    if not parts:
        return {"value": None, "zone": None, "parts": [], "complete": False}
    v = round(sum(p["value"] for p in parts) / len(parts))
    return {"value": v, "zone": "Rückenwind" if v > 60 else "Gegenwind" if v < 40 else "neutral", "parts": parts,
            "complete": len(parts) == 2}


def scores_path():
    return folder() / "rueckenwind.csv"


def read_scores() -> list[dict]:
    p = scores_path()
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return [r for r in csv.DictReader(f)]


def save_scores(b: dict) -> None:
    """At the week close: one value per sector, so that the code can later measure whether it meant anything."""
    rows = [r for r in read_scores() if r["date"] != b["date"]]
    rows += [{"date": b["date"], "sector": s["key"], "value": str(s["tailwind"]["value"])}
             for s in b["sectors"] if s["tailwind"]["value"] is not None]
    p = scores_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "sector", "value"])
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["date"], r["sector"])))


def tailwind_track(key: str, isin: str, day: str) -> dict:
    """Clear values (above 60 or below 40) against the sector ETF minus the MSCI World over the following 91 days."""
    e, b = etf_series(isin, day), bench_series(day)
    pairs = []
    for r in read_scores():
        if r["sector"] != key:
            continue
        v = float(r["value"])
        end = (date.fromisoformat(r["date"]) + timedelta(days=91)).isoformat()
        if 40 <= v <= 60 or end > day:
            continue
        e0, e1, b0, b1 = beobachtung._at(e, r["date"]), beobachtung._at(e, end), beobachtung._at(b, r["date"]), beobachtung._at(b, end)
        if not (e0 and e1 and b0 and b1) or e1[0] <= r["date"]:
            continue
        x = (e1[1] / e0[1] - 1) - (b1[1] / b0[1] - 1)
        pairs.append((v, x))
    agree = sum(1 for v, x in pairs if (v > 60) == (x > 0) and x != 0)
    return {"n": len(pairs), "agree": agree, "enough": len(pairs) >= MIN_N,
            "history": [{"date": r["date"], "value": float(r["value"])} for r in read_scores() if r["sector"] == key][-26:]}


def build(day: str) -> dict:
    events = sorted(load_events(), key=lambda e: e.get("date", ""))
    suggestions = load_suggestions()
    accepted = {x["isin"]: x["accepted"] for x in suggestions if x.get("accepted") and x.get("isin")}
    levels = watchlist_levels()
    try:
        from .config import load_universe
        names = {i: u.name for i, u in load_universe().items()}
    except (OSError, ValueError, KeyError, TypeError):
        names = {}
    out = {"date": day, "name": NAME, "min_n": MIN_N, "sectors": []}
    for s in SECTORS:
        etfs = [{"isin": i, "name": next((b["via"] for b in beobachtung.BRANCHE if b["isin"] == i), i), **_rel(i, day)}
                for i in s["etfs"]]
        ev = [{**{k: e.get(k) for k in ("id", "date", "title", "url", "note")}, **reaction(s["etfs"][0], e["date"], day)}
              for e in events if e.get("sector") == s["key"] and e.get("date", "") <= day]
        hyps = [{**{k: h[k] for k in ("id", "text", "registered", "indicator", "lag", "freq")}, **evaluate(h, day)}
                for h in s["hypotheses"]]
        tw = tailwind(s, etfs, day)
        tw["track"] = tailwind_track(s["key"], s["etfs"][0], day)
        out["sectors"].append({"key": s["key"], "name": s["name"], "values": s["values"], "etfs": etfs,
                               "indicators": [_indicator(k, day) for k in s["indicators"]],
                               "hypotheses": hyps, "hypothesis": hyps[0], "events": ev[-8:], "tailwind": tw,
                               "stocks": [{"isin": i, "name": names.get(i, i), "level": levels.get(i, "noch nicht analysiert"),
                                           **({"suggested": accepted[i]} if i in accepted else {})}
                                          for i in s.get("stocks", [])],
                               "suggestions": [{k: x.get(k) for k in ("name", "isin", "reason", "added")}
                                               for x in suggestions if x.get("sector") == s["key"] and not x.get("accepted")]})
    return out


def _pct(x) -> str:
    return "–" if x is None else f"{x * 100:+.1f} %".replace(".", ",").replace("-", "−")


def _pp(x) -> str:
    return "–" if x is None else f"{x:+.1f} Pp.".replace(".", ",", 1).replace("-", "−")


def _num(x) -> str:
    s = f"{x:,.2f}" if abs(x) < 1000 else f"{x:,.0f}"
    s = s.replace(",", " ").replace(".", ",").replace(" ", ".")
    return s[:-3] if s.endswith(",00") else s


def hypothesis_line(h: dict) -> str:
    def part(m, label):
        if not m["n"]:
            return f"{label}: noch keine Paare"
        tail = "" if m["enough"] else f", zu wenig Daten (ab {MIN_N})"
        return f"{label}: Richtung stimmte {m['agree']} von {m['n']} (r {m['r'] if m['r'] is not None else '–'}{tail})"
    return f"{part(h['seit_start'], 'seit Registrierung')}; {part(h['rueckblick'], 'Rückblick, nur zur Einordnung')}"


def lines(b: dict, since: str | None = None) -> list[str]:
    """Short lines per sector for the command and the weekly review; events from since on."""
    out = []
    for s in b["sectors"]:
        rel = "; ".join(f"{e['name']}: gegen MSCI World 1 M {_pct(e['m1'])}, 3 M {_pct(e['m3'])}, 6 M {_pct(e['m6'])}"
                        for e in s["etfs"] if e["last"] is not None) or "Branchen-ETF noch ohne Kurse"
        ind = "; ".join(f"{i['name']} {i['period']}{' (läuft)' if i['running'] else ''}: {_num(i['period_value'])} {i['unit']} "
                        f"({_pp(i['change']) if i['change_kind'] == 'pp' else _pct(i['change'])} zur Vorperiode)"
                        for i in s["indicators"] if i["period_value"] is not None) or "noch keine Indikatoren"
        hyps = " ".join(f"Hypothese {h['id']}: {hypothesis_line(h)}." for h in s["hypotheses"])
        tw = s.get("tailwind") or {}
        wind = (f" Rückenwind-Wert {tw['value']} von 100 ({tw['zone']}{'' if tw.get('complete') else ', unvollständig'}; "
                + ", ".join(f"{p['name']} {p['value']}" for p in tw["parts"]) + "; nur beobachten, kein Kaufsignal)."
                if tw.get("value") is not None else "")
        out.append(f"{s['name']} – {rel}. {ind}. {hyps}{wind}")
        for e in s["events"]:
            if since and e["date"] < since:
                continue
            out.append(f"{s['name']}, Ereignis {e['date']}: {e['title']} (gegen MSCI World nach 5 Tagen {_pct(e['e5'])}, "
                       f"nach 20 Tagen {_pct(e['e20'])})")
    return out


def logo() -> Path | None:
    """The small logo for the weekly mail, if the user has added it."""
    p = root() / "assets" / "hyperion-96.png"
    return p if p.exists() else None


def export(day: str) -> dict:
    from . import rangliste                          # the Rangliste joins Metis's analyses and Hyperion's sectors
    b = build(day)
    try:
        from .config import load_universe
        stocks = {i for i, u in load_universe().items() if u.kind == "stock"}
    except (OSError, ValueError, KeyError, TypeError):
        stocks = set()
    b["rangliste"] = rangliste.build(b, stocks)
    from . import einstufungen                       # does the stage tell anything? measured, nothing bought
    try:
        b["einstufungen"] = einstufungen.summary(day)
    except (OSError, ValueError, KeyError, StopIteration):
        b["einstufungen"] = None
    return b
