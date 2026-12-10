"""German number formatting for reports and notes."""

WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def eur(x: float) -> str:
    text = f"{x:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return f"{text} €"


def pct(x: float, signed: bool = True) -> str:
    value = round(x * 100, 1) + 0.0                 # + 0.0 turns -0.0 into 0.0
    text = f"{value:+.1f}" if signed and value else f"{value:.1f}"
    return text.replace(".", ",") + " %"
