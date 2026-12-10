"""Outage watch: did the daily run of a trading day reach main? Run by .github/workflows/ausfall.yml.

GitHub's cron runs in UTC and knows no summer time. The workflow fires on weekdays at 21:45 and 22:45 UTC; only the
firing whose scheduled time is 23:45 in Berlin checks (winter 22:45 UTC, summer 21:45 UTC), the other one does nothing.
The day checked is the Berlin date of that scheduled time, even when GitHub starts the job late, after midnight.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import kalender, projekt

BERLIN = ZoneInfo("Europe/Berlin")
CHECK_HOUR = 23                      # Berlin; the daily run starts at 22:20


def due_day(schedule: str | None, now_utc: datetime) -> str | None:
    """The Berlin date whose daily run this firing checks, or None when this firing is the one to skip.

    Without a schedule (started by hand) the last due day: today after 23:00 Berlin, otherwise yesterday."""
    if schedule:
        minute, hour = (int(x) for x in schedule.split()[:2])
        planned = now_utc.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if planned > now_utc:                                 # GitHub started late, after midnight UTC
            planned -= timedelta(days=1)
        local = planned.astimezone(BERLIN)
        return local.date().isoformat() if local.hour == CHECK_HOUR else None
    local = now_utc.astimezone(BERLIN)
    return (local.date() if local.hour >= CHECK_HOUR else local.date() - timedelta(days=1)).isoformat()


def missing(day: str, subjects: list[str]) -> bool:
    """A trading day without a commit "Tageslauf <day>" on main."""
    return kalender.is_trading_day(day) and f"Tageslauf {day}" not in {s.strip() for s in subjects}


def warning(day: str) -> tuple[str, str]:
    """Subject and text of the warning mail."""
    d = f"{day[8:10]}.{day[5:7]}.{day[:4]}"
    ln = projekt.links()
    return (f"Metis · Tageslauf {day} fehlt",
            f"Bis 23:45 Uhr ist auf main kein Commit „Tageslauf {day}“ angekommen, obwohl der {d} laut Kalender ein "
            "Handelstag ist (Xetra geöffnet).\n\n"
            "Mögliche Ursachen: Die geplante Aufgabe ist nicht gestartet oder abgebrochen, der Scalable-Connector war "
            "nicht erreichbar, es gab keinen frischen Kurs des Benchmark-ETF, oder die Prüfung (python -m depot verify) "
            "hat den Commit verhindert.\n\n"
            "Bitte den Lauf in der Claude-App ansehen. Fehlt der Tag, holt der nächste Tageslauf ihn nicht nach; "
            "die offenen Orders gelten dann für den nächsten abgerechneten Handelstag.\n\n"
            + (f"Dashboard: {ln['dashboard']}\n" if ln["dashboard"] else "")
            + (f"Repository: {ln['repo']}/commits/main\n" if ln["repo"] else "")
            + "\nDiese Mail schickt der Ausfall-Wächter (.github/workflows/ausfall.yml).")


def check(schedule: str | None, now_utc: datetime, subjects: list[str], day: str | None = None) -> tuple[str | None, bool]:
    """The day checked (None: nothing to check now) and whether its run is missing."""
    day = day or due_day(schedule, now_utc)
    if day is None:
        return None, False
    return day, missing(day, subjects)
