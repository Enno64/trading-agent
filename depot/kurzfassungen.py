"""Kurzfassungen: short plain-language summaries Metis writes per dashboard area into the decision.

`kurzfassungen` in decisions/TAG.json holds one text per area; the dashboard shows, per area, the newest text of
any decision (with its date). The code only checks form and length; the words are Metis's.
"""
import re

KEYS = {
    "gold_bitcoin": "Gold und Bitcoin",
    "asien": "Asien",
    "radar": "Polymarket-Radar",
    "korridor": "Ereignisse & Korridor",
    "watchlist": "Watchlist",
    "makro": "Makro-Kompass",
    "hyperion": "Hyperion",
}
REGIONS = {"global": "Global", "us": "USA", "eu": "Europa", "asien": "Asien"}
MAX_CHARS = 600


def problems(decision: dict | None) -> list[str]:
    """Form errors in `kurzfassungen` (a missing field is fine)."""
    k = (decision or {}).get("kurzfassungen")
    if k is None:
        return []
    if not isinstance(k, dict):
        return ["kurzfassungen muss ein Objekt sein"]
    out = []
    texts = {key: v for key, v in k.items() if key != "regionen"}
    regions = k.get("regionen")
    if regions is not None and not isinstance(regions, dict):
        out.append("kurzfassungen.regionen muss ein Objekt sein")
        regions = {}
    for key in texts:
        if key not in KEYS:
            out.append(f"kurzfassungen.{key}: unbekannt – erlaubt: {', '.join(KEYS)}, regionen")
    for key in regions or {}:
        if key not in REGIONS:
            out.append(f"kurzfassungen.regionen.{key}: unbekannt – erlaubt: {', '.join(REGIONS)}")
    for name, v in [(f"kurzfassungen.{a}", b) for a, b in texts.items()] + \
                   [(f"kurzfassungen.regionen.{a}", b) for a, b in (regions or {}).items()]:
        if not isinstance(v, str) or not v.strip():
            out.append(f"{name}: Text fehlt")
            continue
        if len(v) > MAX_CHARS:
            out.append(f"{name}: {len(v)} Zeichen, höchstens {MAX_CHARS}")
        if re.search(r"https?://", v):
            out.append(f"{name}: keine Links im Text")
    return out


def latest(decisions: list[dict]) -> dict:
    """Per area the newest non-empty text: {key: {"text", "date"}}, regions under "regionen"."""
    out, regions = {}, {}
    for d in sorted(decisions, key=lambda x: str(x.get("date", ""))):
        k = d.get("kurzfassungen")
        if not isinstance(k, dict):
            continue
        for key in KEYS:
            if isinstance(k.get(key), str) and k[key].strip():
                out[key] = {"text": k[key].strip(), "date": d.get("date", "")}
        for key in REGIONS:
            r = k.get("regionen") if isinstance(k.get("regionen"), dict) else {}
            if isinstance(r.get(key), str) and r[key].strip():
                regions[key] = {"text": r[key].strip(), "date": d.get("date", "")}
    if regions:
        out["regionen"] = regions
    return out
