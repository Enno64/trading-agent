"""Audio briefing: the daily update as a text to be read aloud.

`python -m depot report TAG` writes it to reports/TAG-audio.txt next to the update; `python -m depot audio TAG` shows it.
The mail workflow (.github/workflows/bericht.yml) turns it into an MP3 with a cloud voice (.github/scripts/tts.py) and
attaches it to the update. Nothing here computes a new number: the depot figures come from the report, the words from
Claude's decision. This module only orders them for listening and spells out what a voice would stumble over
(%, €, $, dates, abbreviations, links).
"""
import re
from datetime import date

from .config import Instrument, label
from .fmt import pct

MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]
DAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
# Dashboard areas read aloud every day, then at the week close; the regions stay on the page (too long to listen to)
DAILY = (("gold_bitcoin", "Gold und Bitcoin"), ("asien", "Asien"), ("korridor", "Kursverlauf und Termine"),
         ("radar", "Prognosemärkte"), ("watchlist", "Watchlist"))
WEEKLY = (("makro", "Makro-Lage der Woche"), ("hyperion", "Trends in den Branchen"))
MEDIA_MAX = 3
CHARS_PER_MINUTE = 900          # rough speaking pace of the voices, only for the length hint

ABBREVIATIONS = [                     # (pattern, spoken); applied in this order
    (r"\bz\.\s?B\.", "zum Beispiel"), (r"\bu\.\s?a\.", "unter anderem"), (r"\bd\.\s?h\.", "das heißt"),
    (r"\bbzw\.", "beziehungsweise"), (r"\bca\.", "circa"), (r"\binkl\.", "inklusive"), (r"\bggü\.", "gegenüber"),
    (r"\bvs\.", "gegen"), (r"\bNr\.", "Nummer"), (r"\bBio\.", "Billionen"), (r"\bMrd\.", "Milliarden"),
    (r"\bMio\.", "Millionen"), (r"\bTsd\.", "Tausend"), (r"%-Punkte", "Prozentpunkte"),
    (r"(\d)\s?pp\b", r"\1 Prozentpunkte"), (r"\bQ1\b", "erstes Quartal"), (r"\bQ2\b", "zweites Quartal"),
    (r"\bQ3\b", "drittes Quartal"), (r"\bQ4\b", "viertes Quartal"),
]
DOMAIN = re.compile(r"\b(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|gov|net|de|eu|io|info|int|fr|it|ch|jp|uk)\b"
                    r"(?:/\S*)?", re.I)


def _date(d: int, m: int, y: str = "") -> str:
    return f"{d}. {MONTHS[m - 1]}" + (f" {y}" if y else "")


def speak(text: str) -> str:
    """One text from the decision or the report, made easy to read aloud; the numbers stay as they are."""
    t = str(text or "")
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1", t)              # Markdown link: keep the words
    t = re.sub(r"https?://\S+", "", t)
    t = DOMAIN.sub("", t)
    t = re.sub(r"[*_`]+", "", t)
    t = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b",
               lambda m: _date(int(m[3]), int(m[2]), m[1]) if 1 <= int(m[2]) <= 12 else m[0], t)
    t = re.sub(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})?(?!\d)",
               lambda m: _date(int(m[1]), int(m[2]), m[3] or "") if 1 <= int(m[2]) <= 12 and 1 <= int(m[1]) <= 31
               else m[0], t)
    for pattern, spoken in ABBREVIATIONS:
        t = re.sub(pattern, spoken, t)
    t = re.sub(r"(\d)\s*[–—-]\s*(\d)", r"\1 bis \2", t)                     # ranges such as 4,00–4,25
    t = re.sub(r"(^|[\s(„\"/])[−–-](?=\d)", r"\1minus ", t)                  # signs, also the typographic minus
    t = re.sub(r"(^|[\s(„\"/])\+(?=\d)", r"\1plus ", t)
    t = re.sub(r"\$\s?(\d[\d.,]*)", r"\1 Dollar", t)
    t = t.replace("US-$", "US-Dollar").replace("$", " Dollar ").replace("€", " Euro ").replace("%", " Prozent ")
    t = re.sub(r"\bFolge\s*#\s*(?=\d)", "Folge ", t)
    t = t.replace("&", " und ").replace("×", " mal ").replace("→", " zu ").replace("#", " Nummer ")
    t = re.sub(r"\s[–—]\s", ", ", t).replace(";", ",").replace("/", ", ")
    t = t.replace("(", ", ").replace(")", ", ")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+([,.:!?])", r"\1", t)
    t = re.sub(r",(\s*,)+", ",", t)
    t = re.sub(r",\s*([.:!?])", r"\1", t)
    t = re.sub(r"([.:!?])\s*,", r"\1", t)
    t = re.sub(r"^[,\s]+", "", t)
    return t.strip()


def _sentence(text: str) -> str:
    t = speak(text).rstrip(",")
    return t if not t or t[-1] in ".!?:" else t + "."


def _euro(x: float) -> str:
    """A depot value for the ear: whole euros, German thousands separator."""
    return f"{x:,.0f}".replace(",", ".") + " Euro"


def _pct(x: float) -> str:
    return speak(pct(x))


def script(day: str, f: dict, decision: dict | None, universe: dict[str, Instrument], bench: str,
           week_close: bool) -> str:
    """The spoken briefing: f are the report's facts (depot/report.py, _facts), decision is decisions/TAG.json."""
    decision = decision or {}
    bench_name = label(universe, bench)
    d = date.fromisoformat(day)
    parts = [f"Guten Morgen. Hier ist Metis mit dem Briefing zum Handelstag am {DAYS[d.weekday()]}, "
             f"{_date(d.day, d.month)}. Gelesen von einer künstlichen Stimme, gehandelt wird nur auf Papier."]
    if f.get("tldr"):
        parts.append("Kurz gesagt. " + " ".join(_sentence(x) for x in f["tldr"]))
    depot = (f"Das Depot steht bei {_euro(f['equity'])}, {_pct(f['today'])} zum Vortag. "
             f"Seit dem Start sind es {_pct(f['since_start'])}, der Maßstab {_pct(f['benchmark'])}.")
    if f.get("level") != "ok":
        depot += f" Achtung, Status: {_sentence(f['status'])}"
    singles = [p for p in f.get("positions", []) if p["name"] != bench_name]
    if singles:
        depot += " Einzelwerte im Depot: " + ", ".join(f"{speak(p['name'])} mit {speak(pct(p['weight'], signed=False))}"
                                                       for p in singles) + "."
    parts.append(depot)
    trades = [f"{'Kauf' if e['side'] == 'buy' else 'Verkauf'} von {e['qty']} Stück {speak(label(universe, e['isin']))}"
              for e in f.get("done", [])]
    if trades:
        parts.append("Heute ausgeführt: " + ", ".join(trades) + ".")
    orders = [f"{'Kauf' if o.side == 'buy' else 'Verkauf'} von {o.qty} Stück {speak(label(universe, o.isin))}"
              for o in f.get("pending", [])]
    parts.append(("Für den nächsten Handelstag geplant: " + ", ".join(orders) + ".") if orders
                 else "Für den nächsten Handelstag sind keine Orders geplant.")
    if decision.get("summary"):
        parts.append("Die Lage. " + _sentence(decision["summary"]))
    kurz = decision.get("kurzfassungen") if isinstance(decision.get("kurzfassungen"), dict) else {}
    if f.get("watch") and not str(kurz.get("korridor") or "").strip():     # the outlook in short beats the long list
        parts.append("Im Blick. " + " ".join(_sentence(w) for w in f["watch"]))
    for key, name in DAILY + (WEEKLY if week_close else ()):
        if isinstance(kurz.get(key), str) and kurz[key].strip():
            parts.append(f"{name}. " + _sentence(kurz[key]))
    review = decision.get("review") if isinstance(decision.get("review"), dict) else {}
    if week_close and str(review.get("conclusion") or "").strip():
        parts.append("Das Fazit der Woche von Mnemosyne. " + _sentence(review["conclusion"])
                     + " Der ganze Wochenrückblick kommt als eigene Mail.")
    taken: dict[str, list[str]] = {}
    for x in [x for x in f.get("medien", []) if x["lead"].startswith("Was Metis mitnimmt")][:MEDIA_MAX]:
        taken.setdefault(x["lead"].split("–", 1)[1].strip().rstrip(":"), []).append(_sentence(x["tail"]))
    if taken:
        parts.append("Aus Videos und Podcasts. " + " ".join(f"{speak(name)}: " + " ".join(texts)
                                                            for name, texts in taken.items()))
    new = [x for x in f.get("medien", []) if not x["lead"].startswith(("Was Metis", "Transkript"))]
    if new:
        parts.append(f"Neu erschienen {'ist eine Folge' if len(new) == 1 else f'sind {len(new)} Folgen'} "
                     "in den beobachteten Kanälen. Die Links stehen im Tagesupdate.")
    parts.append("Das war das Briefing von Metis. Alle Zahlen und Quellen stehen im Tagesupdate und im Dashboard. "
                 "Das ist keine Anlageberatung.")
    return "\n\n".join(p for p in parts if p.strip()) + "\n"
