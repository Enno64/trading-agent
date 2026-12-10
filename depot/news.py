"""Meldungen für das Laufband im Dashboard: aus den Nachrichtenläufen (13:00 und 17:30) und dem Tageslauf.

Ein Nachrichtenlauf schreibt data/news/TAG.json:
{"date": "TAG", "updated": "HH:MM", "items": [{"time": "HH:MM", "text": "…", "source": "…", "url": "https://…"}]}
Der Text ist ein Satz in eigenen Worten (höchstens 120 Zeichen), die Quelle ist genannt, ein Link nur mit https.
"""
import json
import re

from .config import root

MAX_TEXT = 120
MAX_ITEMS = 20                   # bis zu 15 allgemeine und 3–5 aus Asien (region „Asien“)
REGIONS = ("Asien",)
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def folder():
    return root() / "data" / "news"


def path(day: str):
    return folder() / f"{day}.json"


def load(day: str) -> dict | None:
    p = path(day)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def problems(doc: dict, day: str) -> list[str]:
    out = []
    if doc.get("date") != day:
        out.append(f"date muss {day} sein")
    if not TIME.match(str(doc.get("updated") or "")):
        out.append("updated muss HH:MM sein")
    items = doc.get("items")
    if not isinstance(items, list) or not items:
        out.append("items fehlen")
        return out
    if len(items) > MAX_ITEMS:
        out.append(f"höchstens {MAX_ITEMS} Meldungen")
    for n, it in enumerate(items, 1):
        if not isinstance(it, dict):
            out.append(f"Meldung {n}: muss ein Objekt sein")
            continue
        text = str(it.get("text") or "").strip()
        if not text:
            out.append(f"Meldung {n}: text fehlt")
        elif len(text) > MAX_TEXT:
            out.append(f"Meldung {n}: text länger als {MAX_TEXT} Zeichen")
        if re.search(r"https?://|<|>", text):
            out.append(f"Meldung {n}: text ohne Links und spitze Klammern")
        if not str(it.get("source") or "").strip():
            out.append(f"Meldung {n}: source fehlt")
        if it.get("url") and not str(it["url"]).startswith("https://"):
            out.append(f"Meldung {n}: url muss mit https:// beginnen")
        if it.get("time") and not TIME.match(str(it["time"])):
            out.append(f"Meldung {n}: time muss HH:MM sein")
        if it.get("region") and it["region"] not in REGIONS:
            out.append(f"Meldung {n}: region nur {', '.join(REGIONS)}")
    return out


def _clean(it: dict, day: str, origin: str) -> dict | None:
    if not isinstance(it, dict) or not str(it.get("text") or "").strip():
        return None
    url = str(it.get("url") or "")
    t = str(it.get("time") or "")
    return {"date": day, "time": t if TIME.match(t) else "", "text": str(it["text"]).strip()[:160],
            "source": str(it.get("source") or "").strip()[:40], "url": url if url.startswith("https://") else "",
            "origin": origin, "region": str(it.get("region") or "") if it.get("region") in REGIONS else ""}


def export(decision: dict | None) -> dict:
    """The newest news file plus the headlines of the latest decision, newest first, without duplicates."""
    files = sorted(folder().glob("*.json")) if folder().exists() else []
    items, updated = [], None
    if files:
        doc = json.loads(files[-1].read_text(encoding="utf-8"))
        updated = f"{doc.get('date', files[-1].stem)} {doc.get('updated', '')}".strip()
        items += [x for x in (_clean(i, doc.get("date", files[-1].stem), "Nachrichtenlauf")
                              for i in doc.get("items") or []) if x]
    if decision:
        items += [x for x in (_clean(i, decision.get("date", ""), "Tageslauf")
                              for i in decision.get("headlines") or []) if x]
    seen, out = set(), []
    for it in sorted(items, key=lambda i: (i["date"], i["time"]), reverse=True):
        key = it["text"].lower()[:60]
        if key not in seen:
            seen.add(key)
            out.append(it)
    return {"updated": updated, "items": out[:MAX_ITEMS]}
