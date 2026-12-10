"""Rangliste: the ten most advanced single stocks, from Metis's analyses and Hyperion's sectors.

Only an overview, nothing here changes trading: buying still needs the stage "Kandidat" and the strategy in CLAUDE.md.
The order is fixed and simple so anyone can follow it:

1. stage in research/watchlist.md: "Kandidat" before "Beobachten" ("Kein Kandidat" is never listed);
2. check points backed for a purchase (column "Prüfpunkte dafür (belegt)"): a fully backed one counts 1, a partly
   backed one ("teilweise") 0.5;
3. only on a tie: the Rückenwind-Wert of the stock's Hyperion sector (the highest if it has several; a stock outside
   all sectors counts as neutral 50). The value is not validated yet, so it only breaks ties.

The reason shown for each rank is put together from these three parts and Metis's own words in the watchlist
("Auslöser für „Kandidat“"). Each week close saves the list to data/scouting/rangliste.csv, so it can be checked
later whether the top ranks did better than the rest.
"""
import csv
import re

from .config import root

TOP = 10
LEVELS = ("Kandidat", "Beobachten")
POINTS = {1: "Bewertung", 2: "Gewinnrevisionen", 3: "Reaktion auf Zahlen", 4: "Qualität und Bilanz", 5: "Termine"}
NEUTRAL = 50


def _rows() -> list[dict]:
    """Rows of the stage tables in research/watchlist.md, as {column: cell} plus the stage."""
    p = root() / "research" / "watchlist.md"
    if not p.exists():
        return []
    out, level, head = [], None, None
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            title = line[3:].strip()
            level, head = (title if title in LEVELS + ("Kein Kandidat",) else None), None
        elif level and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if head is None:
                head = cells
            elif not set("".join(cells)) <= set("-: "):
                row = dict(zip(head, cells))
                isin = row.get("ISIN", "")
                if len(isin) == 12 and isin[:2].isalpha():
                    out.append({**row, "_level": level})
    return out


def _col(row: dict, word: str) -> str:
    return next((v for k, v in row.items() if word.lower() in k.lower()), "")


def points(text: str) -> tuple[list[int], list[int]]:
    """Backed and partly backed check points from cells like "3, 4; 2 teilweise" or "4 nur teilweise; 1 teilweise (…)"."""
    full, part = [], []
    for seg in str(text or "").split(";"):
        m = re.match(r"\s*([1-5](?:\s*(?:,|und|/|&)\s*[1-5])*)(.*)", seg)
        if not m:
            continue
        nums = [int(n) for n in re.findall(r"[1-5]", m.group(1))]
        target = part if "teilweise" in m.group(2).split("(")[0] else full
        target += [n for n in nums if n not in full + part]
    return sorted(full), sorted(part)


def _names(nums: list[int]) -> str:
    return ", ".join(POINTS[n] for n in nums)


def _sectors(scout: dict | None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for s in (scout or {}).get("sectors", []):
        tw = s.get("tailwind") or {}
        for x in s.get("stocks", []):
            out.setdefault(x["isin"], []).append({"key": s["key"], "name": s["name"], "value": tw.get("value"),
                                                   "complete": bool(tw.get("complete"))})
    return out


def build(scout: dict | None, universe: set[str] | None = None) -> dict:
    """The Rangliste from the watchlist and a Hyperion build (scouting.build); `scout` may be None.

    With the stocks of the universe, `pending` counts those without a row in the watchlist yet (not analysed)."""
    rows = _rows()
    sectors = _sectors(scout)
    ranked = []
    for r in rows:
        if r["_level"] not in LEVELS:
            continue
        full, part = points(_col(r, "Prüfpunkte"))
        secs = sorted((s for s in sectors.get(r["ISIN"], []) if s["value"] is not None), key=lambda s: -s["value"])
        best = secs[0] if secs else None
        ranked.append({"isin": r["ISIN"], "name": _col(r, "Wert"), "level": r["_level"],
                       "score": len(full) + 0.5 * len(part), "full": full, "partial": part,
                       "tailwind": best["value"] if best else None, "sector": best["name"] if best else None,
                       "sector_key": best["key"] if best else None,
                       "tailwind_complete": best["complete"] if best else None,
                       "sectors": [s["name"] for s in secs],
                       "next": _col(r, "Auslöser"), "against": _col(r, "Gegen"), "date": _col(r, "Termin"),
                       "kurz": _col(r, "Kurz gesagt")})
    ranked.sort(key=lambda x: (LEVELS.index(x["level"]), -x["score"],
                               -(x["tailwind"] if x["tailwind"] is not None else NEUTRAL), x["name"]))
    top = ranked[:TOP]
    for n, x in enumerate(top, 1):
        x["rank"] = n
        x["reason"] = reason(x)
    analysed = {r["ISIN"] for r in rows}
    return {"top": top, "candidates": sum(1 for x in ranked if x["level"] == "Kandidat"), "eligible": len(ranked),
            "analysed": len(analysed), "pending": len(set(universe) - analysed) if universe else 0}


def reason(x: dict) -> str:
    parts = []
    if x["full"]:
        parts.append(f"{len(x['full'])} Prüfpunkt{'e' if len(x['full']) > 1 else ''} belegt ({_names(x['full'])})")
    if x["partial"]:
        parts.append(f"teilweise: {_names(x['partial'])}")
    if not parts:
        parts.append("noch kein Prüfpunkt belegt")
    if x["tailwind"] is not None:
        parts.append(f"Rückenwind {x['sector']} {x['tailwind']:g}" + ("" if x["tailwind_complete"] else " (vorläufig)"))
    else:
        parts.append("kein Hyperion-Bereich (zählt neutral)")
    return "; ".join(parts)


def lines(board: dict) -> list[str]:
    if not board["top"]:
        return ["Rangliste: noch kein Wert mit Stufe „Kandidat“ oder „Beobachten“."]
    n = board["candidates"]
    head = (f"{n} Kandidat{'en' if n != 1 else ''} vorn, danach Werte der Stufe „Beobachten“" if n
            else "noch kein Kandidat, deshalb die am weitesten fortgeschrittenen Werte der Stufe „Beobachten“")
    out = [f"Rangliste (nur Übersicht, kein Kaufsignal): {head}."]
    for x in board["top"]:
        out.append(f"{x['rank']}. {x['name']} ({x['level']}): " + (f"{x['kurz']} – {x['reason']}" if x.get("kurz")
                                                                   else x["reason"]))
    return out


def path():
    return root() / "data" / "scouting" / "rangliste.csv"


FIELDS = ["date", "rank", "isin", "name", "level", "score", "tailwind"]


def save(day: str, board: dict) -> None:
    """The week's list, replacing an earlier save of the same day."""
    p = path()
    rows = []
    if p.exists():
        with p.open(newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["date"] != day]
    rows += [{"date": day, "rank": x["rank"], "isin": x["isin"], "name": x["name"], "level": x["level"],
              "score": f"{x['score']:g}", "tailwind": "" if x["tailwind"] is None else f"{x['tailwind']:g}"}
             for x in board["top"]]
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
