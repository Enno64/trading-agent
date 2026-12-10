"""Gerüchte-Register in research/signale.json: concrete, checkable claims with a probability and a check date.

When a claim is resolved, the code scores how good the probabilities were (Brier score: 0 is perfect,
0.25 is what always saying 50 % would get, lower is better) – per kind of source and for the markets.
Claims of Council members (source_type "Council", source = the member's name as in research/council.md) are also
counted per person: how many of their checkable claims came true.
"""
import json
from datetime import date

from .config import root

MIN_N = 20                      # resolved claims per member before the record counts as reliable
SOURCE_TYPES = ("Unternehmen", "Behörde", "Nachrichtenagentur", "Journalist namentlich", "Analyst",
                "Prognosemarkt", "Newsletter", "Council", "Social Media", "anonym", "Nutzer")


def path():
    return root() / "research" / "signale.json"


def council_members() -> list[str]:
    """Names in the first column of the member table in research/council.md."""
    p = root() / "research" / "council.md"
    if not p.exists():
        return []
    out, table = [], False
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            table = line[3:].strip() == "Mitglieder"
        elif table and line.startswith("|"):
            name = line.strip("|").split("|")[0].strip()
            if name and name != "Name" and not set(name) <= set("-: "):
                out.append(name)
    return out


def member(e: dict) -> str:
    """The Council member a claim comes from; "Council: Name" and "Name" both work."""
    s = str(e.get("source") or "").strip()
    return s[len("Council:"):].strip() if s.startswith("Council:") else s


def load() -> list[dict]:
    p = path()
    return json.loads(p.read_text(encoding="utf-8")).get("entries", []) if p.exists() else []


def _prob(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1


def problems(entries: list[dict], members: list[str] | None = None) -> list[str]:
    """Errors in the register. With `members` (names from research/council.md), Council claims must name one of them."""
    out, ids = [], set()
    for n, e in enumerate(entries, 1):
        name = e.get("id") or f"Eintrag {n}"
        if not e.get("id"):
            out.append(f"{name}: id fehlt")
        elif e["id"] in ids:
            out.append(f"{name}: id doppelt")
        ids.add(e.get("id"))
        for field in ("added", "claim", "source", "check_by"):
            if not str(e.get(field) or "").strip():
                out.append(f"{name}: {field} fehlt")
        for field in ("added", "check_by", "resolved_on"):
            if e.get(field):
                try:
                    date.fromisoformat(e[field])
                except ValueError:
                    out.append(f"{name}: {field} ist kein Datum (YYYY-MM-DD)")
        if e.get("source_type") not in SOURCE_TYPES:
            out.append(f"{name}: source_type {e.get('source_type')!r} – erlaubt: {', '.join(SOURCE_TYPES)}")
        if members and e.get("source_type") == "Council" and member(e) not in members:
            out.append(f"{name}: source {e.get('source')!r} ist kein Mitglied aus research/council.md "
                       "(Name wie in der ersten Spalte der Tabelle)")
        if not _prob(e.get("probability")):
            out.append(f"{name}: probability muss zwischen 0 und 1 liegen")
        if e.get("market_probability") is not None and not _prob(e["market_probability"]):
            out.append(f"{name}: market_probability muss zwischen 0 und 1 liegen oder fehlen")
        if e.get("outcome") not in (None, True, False):
            out.append(f"{name}: outcome muss true, false oder null sein")
        if e.get("outcome") is not None and not e.get("resolved_on"):
            out.append(f"{name}: aufgelöst, aber resolved_on fehlt")
    return out


def due(entries: list[dict], day: str) -> list[dict]:
    return [e for e in entries if e.get("outcome") is None and str(e.get("check_by", "")) <= day]


def scores(entries: list[dict]) -> dict:
    """Brier score of our probabilities overall and per kind of source, and of the market where given."""
    resolved = [e for e in entries if e.get("outcome") is not None and _prob(e.get("probability"))]

    def brier(pairs):
        pairs = list(pairs)
        return (round(sum((p - (1 if o else 0)) ** 2 for p, o in pairs) / len(pairs), 3), len(pairs)) if pairs else (None, 0)

    by_type = {}
    for t in sorted({e.get("source_type") for e in resolved}):
        hits = [e for e in resolved if e.get("source_type") == t]
        b, n = brier((e["probability"], e["outcome"]) for e in hits)
        by_type[t] = {"brier": b, "n": n, "true": sum(1 for e in hits if e["outcome"])}
    own, n = brier((e["probability"], e["outcome"]) for e in resolved)
    with_market = [e for e in resolved if _prob(e.get("market_probability"))]
    market, nm = brier((e["market_probability"], e["outcome"]) for e in with_market)
    own_same, _ = brier((e["probability"], e["outcome"]) for e in with_market)
    return {"resolved": n, "open": sum(1 for e in entries if e.get("outcome") is None), "brier_own": own,
            "by_source_type": by_type, "market": {"n": nm, "brier_market": market, "brier_own_same": own_same}}


def by_member(entries: list[dict]) -> list[dict]:
    """Record per Council member: resolved claims, how many came true, open ones and the Brier score of our
    probabilities on their claims. `enough` once MIN_N claims are resolved."""
    out = {}
    for e in entries:
        if e.get("source_type") != "Council" or not member(e):
            continue
        g = out.setdefault(member(e), {"name": member(e), "resolved": 0, "true": 0, "open": 0, "pairs": []})
        if e.get("outcome") is None:
            g["open"] += 1
            continue
        g["resolved"] += 1
        g["true"] += 1 if e["outcome"] else 0
        if _prob(e.get("probability")):
            g["pairs"].append((e["probability"], e["outcome"]))
    rows = []
    for g in out.values():
        pairs = g.pop("pairs")
        g["brier"] = round(sum((p - (1 if o else 0)) ** 2 for p, o in pairs) / len(pairs), 3) if pairs else None
        g["enough"] = g["resolved"] >= MIN_N
        rows.append(g)
    return sorted(rows, key=lambda g: (-g["resolved"], -g["open"], g["name"]))


def member_lines(entries: list[dict]) -> list[str]:
    """One line per Council member with claims in the register, for the weekly review and the command."""
    out = []
    for g in by_member(entries):
        if g["resolved"]:
            line = f"{g['name']}: {g['true']} von {g['resolved']} prüfbaren Aussagen eingetroffen"
            if g["brier"] is not None:
                line += f", Brier unserer Schätzungen {str(g['brier']).replace('.', ',')}"
            line += "" if g["enough"] else f" (belastbar ab {MIN_N})"
        else:
            line = f"{g['name']}: noch keine Aussage aufgelöst"
        out.append(line + (f"; {g['open']} offen" if g["open"] else ""))
    return out
