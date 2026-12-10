"""Polymarket-Radar: one point per event, sorted into sectors and rings, with relevance for our strategy.

The code groups the daily snapshot (data/polymarket/TAG.json) into events, proposes a sector and a
relevance from keywords and measures the move against last week. Claude adds a German short title,
sector, relevance and two short explanations per event in research/radar.json; that file wins over
the keywords.
"""
import json
import re
from datetime import date

from .config import root

SECTORS = ("Notenbanken & Zinsen", "Konjunktur & Inflation", "Handel & Zölle", "Energie & Rohstoffe",
           "Geopolitik & Konflikte", "Politik & Regierungen", "Tech, KI & Unternehmen")
RELEVANCE = ("hoch", "mittel", "niedrig")
RINGS = ((35, "< 1 Monat"), (100, "1–3 Monate"), (None, "3–12 Monate"))
MIN_EVENT_VOLUME = 1_000_000      # smaller events are too thin to mean much
EXTREME = 0.03                    # below 3 % or above 97 % is shown only if it moves or is pinned with "show"
MOVE = 0.10
PER_SECTOR = 5
TITLE_MAX = 45

# Checked in this order: the first sector with a matching keyword wins.
SECTOR_KEYWORDS = (
    ("Notenbanken & Zinsen", ("fed ", "fed?", "fomc", "ecb", "interest rate", "rate cut", "rate hike", "bps",
                              "powell", "lagarde")),
    ("Handel & Zölle", ("tariff", "trade deal", "trade war", "sanction", "export control")),
    ("Energie & Rohstoffe", ("oil", "crude", "brent", "opec", "gas price", "natural gas", "hormuz", "blockade")),
    ("Konjunktur & Inflation", ("recession", "inflation", "cpi", "gdp", "unemployment", "jobs report", "shutdown",
                                "debt ceiling")),
    ("Tech, KI & Unternehmen", (" ai ", "ai model", "openai", "anthropic", "ipo", "market cap", "largest company",
                                "nvidia", "apple", "microsoft", "google", "alphabet", "amazon", "meta ", "tesla",
                                "spacex", "chip", "semiconductor", "bitcoin")),
    ("Geopolitik & Konflikte", ("invade", "invasion", " war", "ceasefire", "military", "clash", "strike", "nato",
                                "taiwan", "nuke", "nuclear", "troops", "peace deal", "uranium", "capture",
                                "airspace", "missile")),
    ("Politik & Regierungen", ("president", "chancellor", "prime minister", "election", " out as", " out by",
                               "resign", "leader", "head of state", "impeach", "emergency", "regime")),
)
# High relevance: our rules (rate decisions) or our values, directly.
HIGH_KEYWORDS = ("recession", "tariff", "taiwan", "oil", "crude", "brent", "ai bubble", "chip", "semiconductor")


def path():
    return root() / "research" / "radar.json"


def load_curation() -> dict:
    p = path()
    return json.loads(p.read_text(encoding="utf-8")).get("events", {}) if p.exists() else {}


def problems(cur: dict) -> list[str]:
    out = []
    for slug, e in cur.items():
        if not isinstance(e, dict):
            out.append(f"{slug}: Eintrag muss ein Objekt sein")
            continue
        if e.get("hide"):
            continue
        if not str(e.get("title") or "").strip():
            out.append(f"{slug}: title fehlt")
        elif len(e["title"]) > TITLE_MAX:
            out.append(f"{slug}: title länger als {TITLE_MAX} Zeichen")
        if e.get("sector") not in SECTORS:
            out.append(f"{slug}: sector {e.get('sector')!r} – erlaubt: {', '.join(SECTORS)}")
        if e.get("relevance") not in RELEVANCE:
            out.append(f"{slug}: relevance {e.get('relevance')!r} – erlaubt: {', '.join(RELEVANCE)}")
        for field in ("note", "reason"):
            if not str(e.get(field) or "").strip():
                out.append(f"{slug}: {field} fehlt")
            elif re.search(r"https?://|<|>", e[field]):
                out.append(f"{slug}: {field} darf keine Links oder spitzen Klammern enthalten")
    return out


def slug_of(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1] if url else ""


def _text(question: str, slug: str) -> str:
    return f" {question.lower()} {slug.replace('-', ' ')} "


def guess_sector(question: str, slug: str = "") -> str:
    t = _text(question, slug)
    for sector, words in SECTOR_KEYWORDS:
        if any(w in t for w in words):
            return sector
    return "Politik & Regierungen"


def guess_relevance(question: str, sector: str, names: list[str], slug: str = "") -> str:
    t = _text(question, slug)
    if sector == "Notenbanken & Zinsen" or any(w in t for w in HIGH_KEYWORDS) \
            or any(f" {n} " in t or f" {n}'" in t for n in names):
        return "hoch"
    return "niedrig" if sector == "Politik & Regierungen" else "mittel"


GENERIC_WORDS = {"check", "deutsche", "intuitive", "swiss"}   # first words too common to stand for a company on their own


def stock_names(universe) -> list[str]:
    """Lower-case first words of the stocks in the universe, as they appear in market questions."""
    out = set()
    for inst in universe.values():
        if inst.kind == "stock":
            words = inst.name.lower().split()
            word = " ".join(words[:2]) if words[0] in GENERIC_WORDS else words[0]   # "check point", not "check"
            if len(word) >= 3:
                out.add(word)
    return sorted(out)


def ring(days: int) -> int:
    for i, (limit, _) in enumerate(RINGS):
        if limit is None or days <= limit:
            return i
    return len(RINGS) - 1


def events(snapshot: dict, before: dict | None, cur: dict, names: list[str]) -> list[dict]:
    """Every event in the snapshot, with its representative market, move and classification."""
    today = date.fromisoformat(snapshot["date"])
    then = {m["id"]: m for m in (before or {}).get("markets", [])}
    grouped: dict[str, list[dict]] = {}
    for m in snapshot.get("markets", []):
        if m.get("url") and m.get("prices"):
            grouped.setdefault(m["url"], []).append(m)
    out = []
    for url, markets in grouped.items():
        slug = slug_of(url)
        c = cur.get(slug, {})
        pinned = next((m for m in markets if c.get("market") and m["question"].strip() == c["market"].strip()), None)
        rep = pinned or max(markets, key=lambda m: m["prices"][0])
        p_old = then.get(rep["id"], {}).get("prices", [None])[0] if rep["id"] in then else None
        moves = [(abs(m["prices"][0] - then[m["id"]]["prices"][0]), m) for m in markets
                 if m["id"] in then and then[m["id"]].get("prices")]
        biggest = max(moves, key=lambda x: x[0]) if moves else (0.0, None)
        try:
            days = (date.fromisoformat(rep["end"][:10]) - today).days
        except (TypeError, ValueError):
            continue
        sector = c.get("sector") or guess_sector(rep["question"], slug)
        others = sorted((m for m in markets if m is not rep), key=lambda m: -m["prices"][0])[:3]
        out.append({
            "slug": slug, "url": url, "question": rep["question"], "p": rep["prices"][0],
            "p_7d": p_old, "change_7d": None if p_old is None else round(rep["prices"][0] - p_old, 4),
            "moved": biggest[0] >= MOVE - 1e-9,
            "moved_question": biggest[1]["question"] if biggest[1] is not None and biggest[0] >= MOVE - 1e-9 else "",
            "moved_change": round(biggest[1]["prices"][0] - then[biggest[1]["id"]]["prices"][0], 4)
            if biggest[1] is not None and biggest[0] >= MOVE - 1e-9 else None,
            "since": (before or {}).get("date"),
            "volume": sum(m["volume"] for m in markets), "markets": len(markets),
            "end": rep["end"][:10], "days": days, "ring": ring(days),
            "sector": sector,
            "relevance": c.get("relevance") or guess_relevance(rep["question"], sector, names, slug),
            "title": c.get("title") or "", "note": c.get("note") or "", "reason": c.get("reason") or "",
            "curated": bool(c), "hide": bool(c.get("hide")), "show": bool(c.get("show")),
            "others": "; ".join(f"{m['question']} {round(m['prices'][0] * 100)} %" for m in others),
        })
    return out


def candidates(rows: list[dict]) -> list[dict]:
    """Big, open, informative events that are not hidden."""
    return [r for r in rows if not r["hide"] and r["days"] >= 0 and r["volume"] >= MIN_EVENT_VOLUME
            and (r["moved"] or r["show"] or EXTREME <= r["p"] <= 1 - EXTREME)]


def select(rows: list[dict]) -> list[dict]:
    """The points on the radar: candidates that are classified, look highly relevant or moved; a few per sector."""
    rank = {"hoch": 0, "mittel": 1, "niedrig": 2}
    keep = [r for r in candidates(rows) if r["curated"] or r["moved"] or r["relevance"] == "hoch"]
    out = []
    for sector in SECTORS:
        mine = sorted((r for r in keep if r["sector"] == sector),
                      key=lambda r: (not r["moved"], rank[r["relevance"]], -r["volume"]))
        out += mine[:PER_SECTOR]
    return out


def uncurated(rows: list[dict], limit: int = 10) -> list[dict]:
    """Candidates still missing in research/radar.json, the most traded first."""
    return sorted((r for r in candidates(rows) if not r["curated"]), key=lambda r: -r["volume"])[:limit]


def build(snapshot: dict | None, before: dict | None, universe) -> list[dict]:
    if not snapshot:
        return []
    shown = select(events(snapshot, before, load_curation(), stock_names(universe)))
    for r in shown:
        r["date"] = snapshot["date"]
        r["ring_label"] = RINGS[r["ring"]][1]
        if not r["title"]:
            r["title"] = r["question"][:TITLE_MAX]                  # until Claude adds a German title
    return shown
