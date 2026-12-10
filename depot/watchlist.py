"""research/watchlist.md as structured data for the dashboard: the stage tables row by row, the rest as text.

The file stays the place where Metis writes; this only reads it. Inline Markdown (bold, code, links) is kept
in the texts, links to analyses are made absolute with the repo link from projekt.toml.
"""
import re

from . import projekt
from .config import root

STAGES = ("Kandidat", "Beobachten", "Kein Kandidat")
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _absolute(text: str, repo: str) -> str:
    """Relative Markdown links (analysen/…, themen/…) point to the file on GitHub, or lose the link without a repo."""
    def fix(m):
        label, target = m.group(1), m.group(2)
        if target.startswith(("https://", "http://", "#")):
            return m.group(0)
        return f"[{label}]({repo}/blob/main/research/{target})" if repo else label
    return LINK.sub(fix, text)


def parse(text: str, repo: str = "") -> dict:
    doc = {"title": "", "intro": [], "lage": "", "sections": []}
    sec, para = None, []

    def flush():
        if not para:
            return
        joined = _absolute(" ".join(x.strip() for x in para), repo)
        para.clear()
        if sec is None:
            if joined.startswith("**Lage:**"):
                doc["lage"] = joined[len("**Lage:**"):].strip()
            else:
                doc["intro"].append(joined)
        else:
            sec["text"].append(joined)

    for line in text.splitlines():
        if line.startswith("# "):
            flush()
            doc["title"] = line[2:].strip()
        elif line.startswith("## "):
            flush()
            title = line[3:].strip()
            sec = {"title": title, "stage": title if title in STAGES else None, "columns": [], "rows": [], "text": []}
            doc["sections"].append(sec)
        elif line.startswith("|") and sec is not None:
            flush()
            cells = _cells(line)
            if not sec["columns"]:
                sec["columns"] = cells
            elif set("".join(cells)) <= set("-: "):
                continue
            else:
                row = dict(zip(sec["columns"], (_absolute(c, repo) for c in cells)))
                link = LINK.search(row.get("Analyse", ""))
                sec["rows"].append({"name": row.get("Wert", ""), "isin": row.get("ISIN", ""),
                                    "kurz": next((v for k, v in row.items() if k.lower().startswith("kurz")), ""),
                                    "analysis": link.group(2) if link else "", "cells": row})
        elif line.startswith("- "):
            flush()
            para.append(line)
            flush()
        elif not line.strip():
            flush()
        else:
            para.append(line)
    flush()
    return doc


def export() -> dict:
    p = root() / "research" / "watchlist.md"
    if not p.exists():
        return {"title": "Watchlist", "intro": ["Noch keine Watchlist: Sie entsteht mit den ersten Analysen im Tageslauf."],
                "lage": "", "sections": []}
    return parse(p.read_text(encoding="utf-8"), projekt.links()["repo"])
