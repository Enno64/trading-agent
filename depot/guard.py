"""Checks around the daily run: what a run may change, and which runs of the week are missing."""
import subprocess

from . import kalender
from .config import root

# A daily run writes only here. config/, depot/, tests/, CLAUDE.md and research/council.md stay untouched.
ALLOWED = ("data/", "decisions/", "reports/", "state/", "research/inbox/", "research/archiv/", "research/analysen/",
           "research/transkripte/eingang/", "research/transkripte/archiv/")
ALLOWED_FILES = ("research/watchlist.md", "research/termine.md", "research/signale.json", "research/radar.json", "research/ereignisse.json",
                 "research/erwartungen.json", "research/lektionen.json", "research/scouting.json",
                 "research/transkripte/liste.json")


def changed_paths() -> list[str]:
    """Every path git sees as changed, staged, deleted or new – both sides of a rename."""
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=root(),
                         capture_output=True, text=True, check=True).stdout
    paths = []
    for line in out.splitlines():
        entry = line[3:]
        for part in entry.split(" -> "):
            paths.append(part.strip().strip('"'))
    return paths


def forbidden(paths: list[str]) -> list[str]:
    return sorted(p for p in paths if not (p.startswith(ALLOWED) or p in ALLOWED_FILES))


def missing_reports(day: str, start: str | None, existing: set[str]) -> list[str]:
    """Trading days of day's week before day, since the start, without a report. Exchange holidays do not count."""
    return [cur for cur in kalender.trading_days_of_week(day)
            if cur < day and (start is None or cur >= start) and cur not in existing]
