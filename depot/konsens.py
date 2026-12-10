"""Konsens-Abgleich: before a stock becomes a Kandidat, its analysis says what is already priced in and where Metis
deviates from the consensus (analyst grades and price targets, Polymarket, Council). The code only checks that the
section is there and not empty; it never blocks the risk gate.
"""
from .config import root

HEADING = "## Konsens und Abweichung"


def analysis(isin: str):
    """The analysis file of a stock, research/analysen/<ISIN>-<kurzname>.md, or None."""
    hits = sorted((root() / "research" / "analysen").glob(f"{isin}-*.md"))
    return hits[0] if hits else None


def has_section(text: str) -> bool:
    """True if the text has the heading and at least one line of content below it before the next heading."""
    lines = text.splitlines()
    for n, line in enumerate(lines):
        if line.strip() == HEADING:
            for nxt in lines[n + 1:]:
                if nxt.startswith("## "):
                    break
                if nxt.strip().strip("…. -*") and not nxt.lstrip().startswith("#"):
                    return True
            return False
    return False


def missing(isins) -> list[str]:
    """ISINs (in the given order) whose analysis is missing or has no filled section."""
    out = []
    for isin in isins:
        p = analysis(isin)
        if p is None or not has_section(p.read_text(encoding="utf-8")):
            out.append(isin)
    return out
