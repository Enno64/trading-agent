"""Lern-Schleife: what the measured record says, and the register of lessons in research/lektionen.json.

Nothing here changes trading. The code sorts the views (Meilensteine im Korridor) by kind of date and by
direction against the rule of thumb, checks how well the probabilities in the rumour register were calibrated,
and measures each adopted lesson before and after the day it was adopted. Below MIN_N cases a group says
"zu wenig Daten": no lesson may rest on it.

Lessons of kind "Arbeitsweise" only change how Metis makes views; Metis may adopt them itself. Lessons of kind
"Regel" would change the strategy, config/ or CLAUDE.md: they are proposals the user decides on (at the latest in
the three-month evaluation).
"""
import json
from datetime import date

from . import ereignisse, signale
from .config import root

MIN_N = 20                      # fewest cases in a group before it may carry a lesson
KINDS = ("Arbeitsweise", "Regel")
STATUS = ("vorgeschlagen", "angenommen", "abgelehnt")
BUCKETS = ((0.0, 0.2, "0–20 %"), (0.2, 0.4, "20–40 %"), (0.4, 0.6, "40–60 %"), (0.6, 0.8, "60–80 %"),
           (0.8, 1.0001, "80–100 %"))
# what a lesson is about, so the code can measure it before and after: views of one kind of date or one
# direction, rumours of one kind of source, or "allgemein" (not measured)
SCOPE_PREFIXES = ("einschaetzungen", "richtung", "geruechte")
VIEW_KINDS = ("alle", "Fed", "EZB", "US-CPI", "US-Arbeitsmarkt", "Euro-Inflation", "Quartalszahlen", "Termin")


def path():
    return root() / "research" / "lektionen.json"


def load() -> list[dict]:
    p = path()
    return json.loads(p.read_text(encoding="utf-8")).get("entries", []) if p.exists() else []


def _is_date(x) -> bool:
    try:
        date.fromisoformat(str(x))
        return True
    except ValueError:
        return False


def scope_problem(scope) -> str | None:
    if scope == "allgemein":
        return None
    prefix, _, value = str(scope or "").partition(":")
    if prefix == "einschaetzungen" and value in VIEW_KINDS:
        return None
    if prefix == "richtung" and value in ereignisse.DIRECTIONS:
        return None
    if prefix == "geruechte" and (value == "alle" or value in signale.SOURCE_TYPES):
        return None
    return (f"scope {scope!r} – erlaubt: allgemein, einschaetzungen:<{'|'.join(VIEW_KINDS)}>, "
            f"richtung:<{'|'.join(ereignisse.DIRECTIONS)}>, geruechte:<alle|Quellentyp>")


def problems(entries: list[dict]) -> list[str]:
    out, ids = [], set()
    for n, e in enumerate(entries, 1):
        name = e.get("id") or f"Eintrag {n}"
        if not e.get("id"):
            out.append(f"{name}: id fehlt")
        elif e["id"] in ids:
            out.append(f"{name}: id doppelt")
        ids.add(e.get("id"))
        for field in ("added", "observation", "change", "check_by"):
            if not str(e.get(field) or "").strip():
                out.append(f"{name}: {field} fehlt")
        for field in ("added", "check_by", "decided_on"):
            if e.get(field) and not _is_date(e[field]):
                out.append(f"{name}: {field} ist kein Datum (YYYY-MM-DD)")
        if e.get("kind") not in KINDS:
            out.append(f"{name}: kind {e.get('kind')!r} – erlaubt: {', '.join(KINDS)}")
        if e.get("status") not in STATUS:
            out.append(f"{name}: status {e.get('status')!r} – erlaubt: {', '.join(STATUS)}")
        elif e["status"] != "vorgeschlagen" and not e.get("decided_on"):
            out.append(f"{name}: {e['status']}, aber decided_on fehlt")
        if (bad := scope_problem(e.get("scope"))):
            out.append(f"{name}: {bad}")
        if "http" in str(e.get("observation", "")) + str(e.get("change", "")):
            out.append(f"{name}: observation und change ohne Links")
    return out


def review_problems(lessons) -> list[str]:
    """review.lessons in a Friday decision: 0–3 proposals."""
    if lessons is None:
        return []
    if not isinstance(lessons, list):
        return ["review.lessons muss eine Liste sein"]
    out = [] if len(lessons) <= 3 else ["review.lessons: höchstens 3 Vorschläge"]
    for n, x in enumerate(lessons, 1):
        if not isinstance(x, dict):
            out.append(f"review.lessons {n}: muss ein Objekt sein")
            continue
        for field in ("observation", "change", "check_by"):
            if not str(x.get(field) or "").strip():
                out.append(f"review.lessons {n}: {field} fehlt")
        if x.get("kind") not in KINDS:
            out.append(f"review.lessons {n}: kind – erlaubt: {', '.join(KINDS)}")
        if x.get("check_by") and not _is_date(x["check_by"]):
            out.append(f"review.lessons {n}: check_by ist kein Datum (YYYY-MM-DD)")
    return out


# --- what the record says --------------------------------------------------------------------------

def _group(results: list[dict], label: str) -> dict:
    got = [r for r in results if r["n"]]
    return {"group": label, "n": len(got), "hits": sum(r["hits"] for r in got),
            "expected": round(sum(r["expected"] for r in got), 2), "enough": len(got) >= MIN_N}


def by_kind(results: list[dict]) -> list[dict]:
    """Views per kind of date (reports pooled, and per company) against the rule of thumb."""
    out = [_group(results, "alle")]
    for k in VIEW_KINDS[1:]:
        g = [r for r in results if r["kind"] == k]
        if any(r["n"] for r in g):
            out.append(_group(g, k))
    for key in sorted({r["key"] for r in results if r["kind"] == "Quartalszahlen" and r["n"]}):
        out.append(_group([r for r in results if r["key"] == key], f"Quartalszahlen {key}"))
    return out


def by_direction(results: list[dict]) -> list[dict]:
    return [_group([r for r in results if r["direction"] == d], d) for d in ereignisse.DIRECTIONS
            if any(r["n"] and r["direction"] == d for r in results)]


def calibration(entries: list[dict]) -> list[dict]:
    """Rumour register: probability buckets against how often the claims came true, overall and per source type."""
    resolved = [e for e in entries if e.get("outcome") is not None and signale._prob(e.get("probability"))]

    def buckets(es):
        rows = []
        for lo, hi, label in BUCKETS:
            b = [e for e in es if lo <= e["probability"] < hi]
            if b:
                rows.append({"bucket": label, "n": len(b),
                             "p_mean": round(sum(e["probability"] for e in b) / len(b), 3),
                             "rate": round(sum(1 for e in b if e["outcome"]) / len(b), 3), "enough": len(b) >= MIN_N})
        return rows

    out = [{"source_type": "alle", "n": len(resolved), "buckets": buckets(resolved)}] if resolved else []
    for t in sorted({e.get("source_type") for e in resolved}):
        es = [e for e in resolved if e.get("source_type") == t]
        out.append({"source_type": t, "n": len(es), "buckets": buckets(es)})
    return out


def measure(scope: str, results: list[dict], entries: list[dict], start: str = "", end: str = "9999") -> dict | None:
    """The record of one scope between start (inclusive) and end (exclusive)."""
    prefix, _, value = str(scope).partition(":")
    if prefix in ("einschaetzungen", "richtung"):
        pick = [r for r in results if start <= r["date"] < end and
                (value == "alle" or (r["kind"] if prefix == "einschaetzungen" else r["direction"]) == value)]
        g = _group(pick, scope)
        return {"n": g["n"], "hits": g["hits"], "expected": g["expected"]}
    if prefix == "geruechte":
        pick = [e for e in entries if e.get("outcome") is not None and signale._prob(e.get("probability"))
                and start <= str(e.get("resolved_on") or "") < end and (value == "alle" or e.get("source_type") == value)]
        brier = round(sum((e["probability"] - (1 if e["outcome"] else 0)) ** 2 for e in pick) / len(pick), 3) if pick else None
        return {"n": len(pick), "brier": brier}
    return None


def effects(lessons: list[dict], results: list[dict], entries: list[dict]) -> list[dict]:
    """Each lesson with its record before and after it was adopted (adopted ones only)."""
    out = []
    for e in lessons:
        row = dict(e)
        if e.get("status") == "angenommen" and e.get("decided_on") and e.get("scope") != "allgemein":
            row["before"] = measure(e["scope"], results, entries, end=e["decided_on"])
            row["after"] = measure(e["scope"], results, entries, start=e["decided_on"])
        out.append(row)
    return out


def overview(day: str) -> dict:
    """Everything the review and the dashboard show about learning, up to day."""
    results = ereignisse.view_results(day)
    entries = signale.load()
    lessons = load()
    return {"min_n": MIN_N, "kinds": by_kind(results), "directions": by_direction(results),
            "calibration": calibration(entries), "lessons": effects(lessons, results, entries),
            "waiting": [e["id"] for e in lessons if e.get("kind") == "Regel" and e.get("status") == "vorgeschlagen"]}


def _num(x) -> str:
    return f"{x:.1f}".replace(".", ",")


def group_line(g: dict) -> str:
    if not g["n"]:
        return f"{g['group']}: noch nichts gemessen"
    tail = "" if g["enough"] else f" – zu wenig Daten (ab {MIN_N})"
    return f"{g['group']}: Metis {g['hits']} von {g['n']}, Daumenregel {_num(g['expected'])}{tail}"


def lesson_line(e: dict) -> str:
    when = f", prüfen bis {date.fromisoformat(e['check_by']):%d.%m.%Y}" if _is_date(e.get("check_by")) else ""
    status = f" · {e['status']}" if e.get("status") else ""
    line = f"[{e.get('kind', '?')}{status}] {e.get('change', '')} – Anlass: {e.get('observation', '')}{when}"
    b, a = e.get("before"), e.get("after")
    if b and a:
        if "brier" in b:
            fmt = lambda m: f"{m['n']} aufgelöst, Brier {m['brier']}" if m["n"] else "noch nichts"
        else:
            fmt = lambda m: f"{m['hits']} von {m['n']}, Daumenregel {_num(m['expected'])}" if m["n"] else "noch nichts"
        line += f" | vorher {fmt(b)}, nachher {fmt(a)}"
    return line


def calibration_line(c: dict) -> str:
    parts = [f"{b['bucket']}: {b['n']} Fälle, eingetroffen {round(b['rate'] * 100)} %" for b in c["buckets"]]
    tail = "" if any(b["enough"] for b in c["buckets"]) else f" – zu wenig Daten (ab {MIN_N} je Eimer)"
    return f"{c['source_type']}: " + "; ".join(parts) + tail
