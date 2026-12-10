"""Trading calendar: exchange holidays of Xetra and the NYSE, taken from the exchanges' own calendars.

Xetra decides whether a day is a trading day of the depot: the benchmark ETF is traded there, and without a fresh
benchmark price a day cannot be settled. The NYSE only matters for the news runs, which skip a day only when both
exchanges are closed.

Sources (checked 09.12.2026; the exchanges' own sites block automatic downloads, so the dates were read from their
pages and PDFs as found by a web search restricted to the exchanges' domains):
- Xetra: Deutsche Börse, "Handelskalender 2026" and "Handelskalender 2027" (cashmarket.deutsche-boerse.com, PDFs
  Xetra-Handelskalender-2026.pdf and deutsche-Boerse-Handelskalender-2027.pdf). 24 and 31 December are settlement
  days without trading. Ascension Day, Whit Monday and Corpus Christi are trading days.
- NYSE: "Holidays & Trading Hours" (nyse.com/trade/hours-calendars). Early close 1 p.m. ET on 27.11.2026,
  24.12.2026 and 26.11.2027; these count as trading days.

Years outside COVERED have no holidays here: every weekday then counts as a trading day, and `python -m depot
status` says that the calendar has to be extended.
"""
from datetime import date, timedelta

COVERED = (2026, 2027)

XETRA = {
    "2026-01-01": "Neujahr", "2026-04-03": "Karfreitag", "2026-04-06": "Ostermontag", "2026-05-01": "Tag der Arbeit",
    "2026-12-24": "Heiligabend", "2026-12-25": "1. Weihnachtstag", "2026-12-31": "Silvester",
    "2027-01-01": "Neujahr", "2027-03-26": "Karfreitag", "2027-03-29": "Ostermontag",
    "2027-12-24": "Heiligabend", "2027-12-31": "Silvester",
}

NYSE = {
    "2026-01-01": "New Year's Day", "2026-01-19": "Martin Luther King Jr. Day", "2026-02-16": "Washington's Birthday",
    "2026-04-03": "Good Friday", "2026-05-25": "Memorial Day", "2026-06-19": "Juneteenth",
    "2026-07-03": "Independence Day (observed)", "2026-09-07": "Labor Day", "2026-11-26": "Thanksgiving Day",
    "2026-12-25": "Christmas Day",
    "2027-01-01": "New Year's Day", "2027-01-18": "Martin Luther King Jr. Day", "2027-02-15": "Washington's Birthday",
    "2027-03-26": "Good Friday", "2027-05-31": "Memorial Day", "2027-06-18": "Juneteenth (observed)",
    "2027-07-05": "Independence Day (observed)", "2027-09-06": "Labor Day", "2027-11-25": "Thanksgiving Day",
    "2027-12-24": "Christmas Day (observed)",
}

SOURCES = {
    "Xetra": "Deutsche Börse, Handelskalender 2026 und 2027 (cashmarket.deutsche-boerse.com), Stand 09.12.2026",
    "NYSE": "NYSE, Holidays & Trading Hours (nyse.com/trade/hours-calendars), Stand 09.12.2026",
}

WEEKEND = {5: "Samstag", 6: "Sonntag"}


def _d(day) -> date:
    return day if isinstance(day, date) else date.fromisoformat(str(day))


def covered(day) -> bool:
    return _d(day).year in COVERED


def closed_reason(day, exchange: str = "Xetra") -> str | None:
    """Why the exchange is closed on day (weekend or holiday), or None if it trades."""
    d = _d(day)
    if d.weekday() in WEEKEND:
        return WEEKEND[d.weekday()]
    return (XETRA if exchange == "Xetra" else NYSE).get(d.isoformat())


def xetra_open(day) -> bool:
    return closed_reason(day, "Xetra") is None


def nyse_open(day) -> bool:
    return closed_reason(day, "NYSE") is None


def is_trading_day(day) -> bool:
    """A trading day of the depot: Xetra trades (the benchmark ETF's exchange)."""
    return xetra_open(day)


def news_day(day) -> bool:
    """The news runs work when at least one of the two exchanges trades."""
    return xetra_open(day) or nyse_open(day)


def trading_days_of_week(day) -> list[str]:
    d = _d(day)
    monday = d - timedelta(days=d.weekday())
    return [(monday + timedelta(days=i)).isoformat() for i in range(5) if is_trading_day(monday + timedelta(days=i))]


def first_trading_day_of_week(day) -> str | None:
    days = trading_days_of_week(day)
    return days[0] if days else None


def last_trading_day_of_week(day) -> str | None:
    """The week closes here: weekly review, Makro-Kompass, Ausblick der Modelle, Trend-Scouting."""
    days = trading_days_of_week(day)
    return days[-1] if days else None


def is_week_close(day) -> bool:
    return _d(day).isoformat() == last_trading_day_of_week(day)


def previous_trading_day(day) -> str:
    d = _d(day) - timedelta(days=1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d.isoformat()


def lines(day) -> list[str]:
    """What `python -m depot kalender TAG` prints."""
    d = _d(day)
    x, n = closed_reason(d, "Xetra"), closed_reason(d, "NYSE")
    out = [f"{d.isoformat()}: Xetra {'geschlossen (' + x + ')' if x else 'geöffnet'}, "
           f"NYSE {'geschlossen (' + n + ')' if n else 'geöffnet'}"]
    if not is_trading_day(d):
        out.append("Kein Handelstag laut Kalender (Xetra): kein Tageslauf.")
    elif is_week_close(d):
        out.append("Letzter Handelstag der Woche: Wochenabschluss (Mnemosyne, Makro-Kompass, Ausblick, Trend-Scouting).")
    if not news_day(d):
        out.append("Xetra und NYSE geschlossen: kein Nachrichtenlauf.")
    if not covered(d):
        out.append(f"Achtung: Für {d.year} stehen keine Börsenfeiertage in depot/kalender.py – jeder Werktag gilt als "
                   "Handelstag. Kalender aus den Primärquellen ergänzen.")
    return out
