"""Short explanations of the Makro-Kompass for laypeople, put together from fixed texts by code.

Every number in them comes from the compass itself; the texts only say what a reading means.
"""

# What the series measures, and what green, yellow and red mean for it.
# For inflation-like series a reading can be bad in two directions: the red and yellow texts then
# come as (too high, too low).
TEXTS = {
    "INDPRO": ("Wie viel Fabriken, Bergwerke und Versorger in den USA produzieren, verglichen mit dem Vorjahr.",
               "Die Produktion wächst – ein Zeichen für eine robuste Wirtschaft.",
               "Die Produktion wächst kaum, die Industrie tritt auf der Stelle.",
               "Die Produktion schrumpft – oft ein frühes Zeichen für einen Abschwung."),
    "PAYEMS": ("Zahl der Arbeitsplätze in den USA, verglichen mit dem Vorjahr.",
               "Es entstehen deutlich mehr Stellen. Wer Arbeit hat, kauft ein – das stützt Umsätze und Gewinne.",
               "Der Stellenaufbau ist nur noch schwach.",
               "Es gehen Stellen verloren – ein klassisches Zeichen für eine Rezession."),
    "UNRATE": ("Anteil der Arbeitssuchenden in den USA. Bewertet wird vor allem, wie schnell er steigt.",
               "Die Arbeitslosigkeit ist stabil.",
               "Die Arbeitslosigkeit steigt leicht – das lohnt einen genauen Blick.",
               "Die Arbeitslosigkeit steigt schnell. Das ging in der Vergangenheit oft einer Rezession voraus."),
    "CPIAUCSL": ("Wie stark die Verbraucherpreise in den USA in einem Jahr gestiegen sind. Die US-Notenbank strebt 2 % an.",
                 "Die Inflation liegt nahe am Ziel. Das gibt der Notenbank Spielraum für Zinssenkungen.",
                 ("Die Inflation liegt spürbar über dem Ziel. Zinssenkungen werden dadurch weniger wahrscheinlich.",
                  "Die Inflation liegt spürbar unter dem Ziel – ein Hinweis auf eher schwache Nachfrage."),
                 ("Die Inflation liegt weit über dem Ziel. Die Notenbank hält die Zinsen dann eher hoch oder "
                  "erhöht sie – das bremst Aktien.",
                  "Die Preise steigen kaum noch oder fallen – oft ein Zeichen für eine schwache Wirtschaft.")),
    "CP0000EZ19M086NEST": ("Wie stark die Verbraucherpreise im Euroraum in einem Jahr gestiegen sind. Die EZB strebt 2 % an.",
                           "Die Inflation liegt nahe am Ziel. Das gibt der EZB Spielraum für Zinssenkungen.",
                           ("Die Inflation liegt spürbar über dem Ziel. Die EZB wird mit Zinssenkungen vorsichtig sein.",
                            "Die Inflation liegt spürbar unter dem Ziel – ein Hinweis auf eher schwache Nachfrage."),
                           ("Die Inflation liegt weit über dem Ziel. Die EZB hält die Zinsen dann eher hoch oder "
                            "erhöht sie – das bremst Aktien.",
                            "Die Preise steigen kaum noch oder fallen – oft ein Zeichen für eine schwache Wirtschaft.")),
    "T10YIE": ("Welche Inflation Anleger in den USA für die nächsten 10 Jahre erwarten, abgelesen an Anleihekursen.",
               "Die Erwartungen sind gut verankert: Anleger trauen der Notenbank zu, die Inflation im Griff zu behalten.",
               ("Anleger erwarten mehr Inflation als üblich – das kann die Zinsen nach oben treiben.",
                "Anleger erwarten wenig Inflation – oft ein Zeichen, dass sie mit schwächerem Wachstum rechnen."),
               ("Anleger erwarten deutlich mehr Inflation. Das Vertrauen in die Notenbank bröckelt, Zinsen und "
                "Kursschwankungen steigen meist.",
                "Anleger erwarten kaum noch Inflation – das deutet auf Sorgen vor einem Abschwung.")),
    "DGS2": ("Rendite zweijähriger US-Staatsanleihen. Sie zeigt, welche Leitzinsen die Anleger in den nächsten "
             "zwei Jahren erwarten. Bewertet wird der Anstieg über 3 Monate.",
             "Die Zinserwartungen sind ruhig oder sinken – gut für die Bewertung von Aktien.",
             "Die Märkte rechnen mit höheren Leitzinsen als vor drei Monaten.",
             "Die Zinserwartungen steigen schnell. Das drückt meist auf Aktienkurse, besonders bei Wachstumswerten."),
    "DGS10": ("Rendite zehnjähriger US-Staatsanleihen – der wichtigste Zins der Welt für Kredite, Hypotheken und "
              "die Bewertung von Aktien. Bewertet wird der Anstieg über 3 Monate.",
              "Die langen Zinsen sind ruhig oder sinken – das stützt Aktienbewertungen.",
              "Die langen Zinsen ziehen an. Anleihen werden als Alternative zu Aktien attraktiver.",
              "Die langen Zinsen steigen schnell – spürbarer Gegenwind für Aktien, vor allem für teure Wachstumswerte."),
    "T10Y2Y": ("Abstand zwischen zehn- und zweijähriger US-Rendite, die sogenannte Zinskurve.",
               "Die Kurve ist normal: Langes Geld kostet mehr als kurzes.",
               "Die Kurve ist flach – Anleger sind unsicher, wie es mit der Wirtschaft weitergeht.",
               "Die Kurve ist invers: Kurzes Geld kostet mehr als langes. Das ging in den USA fast jeder Rezession "
               "voraus, oft mit ein bis zwei Jahren Vorlauf."),
    "IRLTLT01DEM156N": ("Rendite zehnjähriger Bundesanleihen, der Referenzzins für Europa. Bewertet wird der "
                        "Anstieg über 3 Monate.",
                        "Die Zinsen in Europa sind ruhig oder sinken.",
                        "Die Zinsen in Europa ziehen an – Gegenwind für Aktien und Immobilien.",
                        "Die Zinsen in Europa steigen schnell – deutlicher Gegenwind für Aktien."),
    "BAMLH0A0HYM2": ("Wie viel mehr Zins US-Unternehmen mit schwacher Bonität zahlen müssen als der Staat. "
                     "Ein Fieberthermometer für Stress am Kreditmarkt.",
                     "Die Aufschläge sind niedrig: Anleger sehen wenig Risiko, dass Unternehmen pleitegehen.",
                     "Die Aufschläge sind erhöht – Anleger werden vorsichtiger.",
                     "Die Aufschläge sind hoch: Am Kreditmarkt herrscht Stress, das schlägt oft auf Aktien durch."),
    "BAMLHE00EHYIOAS": ("Wie viel mehr Zins europäische Unternehmen mit schwacher Bonität zahlen müssen. "
                        "Ein Fieberthermometer für Stress am Kreditmarkt in Europa.",
                        "Die Aufschläge sind niedrig: Anleger sehen wenig Ausfallrisiko.",
                        "Die Aufschläge sind erhöht – Anleger werden vorsichtiger.",
                        "Die Aufschläge sind hoch: Am Kreditmarkt herrscht Stress, das schlägt oft auf Aktien durch."),
    "VIXCLS": ("Welche Schwankungen Anleger für den US-Aktienmarkt in den nächsten 30 Tagen erwarten, "
               "oft „Angstbarometer“ genannt.",
               "Unter 20: Die Märkte sind ruhig.",
               "Zwischen 20 und 30: erhöhte Nervosität, größere Tagesschwankungen.",
               "Über 30: Angst an den Märkten, starke Kursschwankungen."),
    "DTWEXBGS": ("Wert des US-Dollars gegenüber den wichtigsten Handelspartnern. Bewertet wird, wie stark er sich in "
                 "3 Monaten bewegt.",
                 "Der Dollar bewegt sich ruhig.",
                 "Der Dollar bewegt sich spürbar. Für uns als Euro-Anleger ändert das den Wert der US-Aktien im Depot.",
                 "Starke Dollar-Bewegung – oft ein Zeichen für Stress oder große Zinsänderungen. US-Werte schwanken "
                 "in Euro dadurch stark."),
    "DCOILBRENTEU": ("Preis für ein Fass Nordseeöl. Bewertet wird, wie stark er sich in 3 Monaten bewegt.",
                     "Der Ölpreis ist ruhig.",
                     "Der Ölpreis schwankt deutlich – das wirkt auf Inflation, Energiekosten und Ölwerte.",
                     "Sehr starke Ölpreisbewegung. Ein Sprung nach oben treibt die Inflation, ein Absturz deutet oft "
                     "auf schwache Nachfrage."),
    "LRHUTTTTDEM156S": ("Anteil der Arbeitssuchenden in Deutschland. Bewertet wird vor allem, wie schnell er steigt.", "Die Arbeitslosigkeit ist stabil.", "Die Arbeitslosigkeit steigt leicht – das lohnt einen genauen Blick.", "Die Arbeitslosigkeit steigt schnell – oft ein Zeichen für einen Abschwung."),
    "LRHUTTTTFRM156S": ("Anteil der Arbeitssuchenden in Frankreich. Bewertet wird vor allem, wie schnell er steigt.", "Die Arbeitslosigkeit ist stabil.", "Die Arbeitslosigkeit steigt leicht – das lohnt einen genauen Blick.", "Die Arbeitslosigkeit steigt schnell – oft ein Zeichen für einen Abschwung."),
    "LRHUTTTTITM156S": ("Anteil der Arbeitssuchenden in Italien. Bewertet wird vor allem, wie schnell er steigt.", "Die Arbeitslosigkeit ist stabil.", "Die Arbeitslosigkeit steigt leicht – das lohnt einen genauen Blick.", "Die Arbeitslosigkeit steigt schnell – oft ein Zeichen für einen Abschwung."),
    "LRUNTTTTJPM156S": ("Anteil der Arbeitssuchenden in Japan. Bewertet wird vor allem, wie schnell er steigt.", "Die Arbeitslosigkeit ist stabil.", "Die Arbeitslosigkeit steigt leicht – das lohnt einen genauen Blick.", "Die Arbeitslosigkeit steigt schnell – oft ein Zeichen für einen Abschwung."),
    "LRUNTTTTKRM156S": ("Anteil der Arbeitssuchenden in Südkorea. Bewertet wird vor allem, wie schnell er steigt.", "Die Arbeitslosigkeit ist stabil.", "Die Arbeitslosigkeit steigt leicht – das lohnt einen genauen Blick.", "Die Arbeitslosigkeit steigt schnell – oft ein Zeichen für einen Abschwung."),
    "ECBDFR": ("Zins, den Banken für Einlagen bei der EZB bekommen – der Leitzins im Euroraum. Bewertet wird der Anstieg über 3 Monate.", "Die Zinsen sind ruhig oder sinken.", "Die Zinsen ziehen an – Gegenwind für Aktien.", "Die Zinsen steigen schnell – deutlicher Gegenwind für Aktien."),
    "IRLTLT01ITM156N": ("Rendite zehnjähriger italienischer Staatsanleihen, ein Gradmesser für Spannungen im Euroraum. Bewertet wird der Anstieg über 3 Monate.", "Die Zinsen sind ruhig oder sinken.", "Die Zinsen ziehen an – Gegenwind für Aktien.", "Die Zinsen steigen schnell – deutlicher Gegenwind für Aktien."),
    "IRSTCI01JPM156N": ("Tagesgeldsatz in Japan, gesteuert von der Bank of Japan. Bewertet wird der Anstieg über 3 Monate.", "Die Zinsen sind ruhig oder sinken.", "Die Zinsen ziehen an – Gegenwind für Aktien.", "Die Zinsen steigen schnell – deutlicher Gegenwind für Aktien."),
    "IRLTLT01JPM156N": ("Rendite zehnjähriger japanischer Staatsanleihen. Bewertet wird der Anstieg über 3 Monate.", "Die Zinsen sind ruhig oder sinken.", "Die Zinsen ziehen an – Gegenwind für Aktien.", "Die Zinsen steigen schnell – deutlicher Gegenwind für Aktien."),
    "IRLTLT01KRM156N": ("Rendite zehnjähriger südkoreanischer Staatsanleihen. Bewertet wird der Anstieg über 3 Monate.", "Die Zinsen sind ruhig oder sinken.", "Die Zinsen ziehen an – Gegenwind für Aktien.", "Die Zinsen steigen schnell – deutlicher Gegenwind für Aktien."),
    "XTEXVA01CNM667S": ("Wert der Exporte aus China, verglichen mit dem Vorjahr. Ein früher Hinweis auf die Nachfrage aus aller Welt.", "Die Exporte wachsen – die Nachfrage nach Waren aus der Region ist robust.", "Die Exporte treten auf der Stelle.", "Die Exporte schrumpfen – ein Zeichen für schwächere Nachfrage, oft früh im Abschwung."),
    "XTEXVA01KRM667S": ("Wert der Exporte aus Südkorea, verglichen mit dem Vorjahr. Ein früher Hinweis auf die Nachfrage aus aller Welt.", "Die Exporte wachsen – die Nachfrage nach Waren aus der Region ist robust.", "Die Exporte treten auf der Stelle.", "Die Exporte schrumpfen – ein Zeichen für schwächere Nachfrage, oft früh im Abschwung."),
    "DEXUSEU": ("Wie viele US-Dollar ein Euro kostet. Bewertet wird, wie stark er sich in 3 Monaten bewegt.", "Der Kurs bewegt sich ruhig.", "Der Kurs bewegt sich spürbar.", "Sehr starke Bewegung – oft ein Zeichen für Stress oder große Zinsänderungen."),
    "DEXJPUS": ("Wie viele Yen ein US-Dollar kostet. Bewertet wird, wie stark er sich in 3 Monaten bewegt.", "Der Kurs bewegt sich ruhig.", "Der Kurs bewegt sich spürbar.", "Sehr starke Bewegung – oft ein Zeichen für Stress oder große Zinsänderungen."),
    "DEXCHUS": ("Wie viele Yuan ein US-Dollar kostet. Bewertet wird, wie stark er sich in 3 Monaten bewegt.", "Der Kurs bewegt sich ruhig.", "Der Kurs bewegt sich spürbar.", "Sehr starke Bewegung – oft ein Zeichen für Stress oder große Zinsänderungen."),
}
RISE3 = ("UNRATE", "DGS2", "DGS10", "IRLTLT01DEM156N", "LRHUTTTTDEM156S", "LRHUTTTTFRM156S", "LRHUTTTTITM156S",
         "LRUNTTTTJPM156S", "LRUNTTTTKRM156S", "ECBDFR", "IRLTLT01ITM156N", "IRSTCI01JPM156N", "IRLTLT01JPM156N",
         "IRLTLT01KRM156N")      # judged by their rise over three months
TARGETS = {"CPIAUCSL": 2.0, "CP0000EZ19M086NEST": 2.0, "T10YIE": 2.2}
MOVES = {"DTWEXBGS": ("Der Dollar ist in drei Monaten gestiegen – US-Werte sind in Euro dadurch mehr wert.",
                      "Der Dollar ist in drei Monaten gefallen – US-Werte sind in Euro dadurch weniger wert."),
         "DCOILBRENTEU": ("Öl ist in drei Monaten teurer geworden.", "Öl ist in drei Monaten billiger geworden."),
         "DEXUSEU": ("Der Euro ist in drei Monaten gestiegen – US-Werte sind in Euro dadurch weniger wert.", "Der Euro ist in drei Monaten gefallen – US-Werte sind in Euro dadurch mehr wert."),
         "DEXJPUS": ("Der Yen ist in drei Monaten schwächer geworden.", "Der Yen ist in drei Monaten stärker geworden."),
         "DEXCHUS": ("Der Yuan ist in drei Monaten schwächer geworden.", "Der Yuan ist in drei Monaten stärker geworden.")}

GROUP_TEXTS = {
    "Wachstum": ("Die Wirtschaft wächst solide.", "Das Wachstum lässt nach.", "Die Wirtschaft schwächelt deutlich."),
    "Inflation": ("Die Teuerung ist im Rahmen.", "Die Inflation weicht spürbar vom Ziel der Notenbanken ab.",
                  "Die Inflation ist ein echtes Problem – Zinssenkungen werden unwahrscheinlicher."),
    "Zinsen": ("Die Zinsen sind ruhig, die Zinskurve normal.",
               "Steigende Zinsen oder eine flache Zinskurve – Gegenwind für Aktienbewertungen.",
               "Starker Zinsdruck – deutlicher Gegenwind für Aktien."),
    "Stress": ("Ruhige Märkte, kein Stress am Kreditmarkt.", "Mehr Nervosität an den Märkten.",
               "Akuter Stress an den Märkten."),
}
TEMPERATURE_TEXTS = ("Insgesamt sieht es entspannt aus: Die meisten Warnzeichen sind aus.",
                     "Gemischtes Bild: einige Warnzeichen an, aber kein Alarm.",
                     "Viele Warnzeichen sind an – ein schwieriges Umfeld für Aktien.")
ZONE_INDEX = {"grün": 0, "gelb": 1, "rot": 2}
TREND_TEXT = {"besser": "Gegenüber dem Vormonat hat sich das verbessert.",
              "schlechter": "Gegenüber dem Vormonat hat sich das verschlechtert."}


def _num(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def _reading(i: dict) -> str:
    unit = {"%": " %", "Pp": " Prozentpunkte", "Punkte": " Punkte", "$": " Dollar", "Yen": " Yen",
            "Yuan": " Yuan"}.get(i.get("unit"), "")
    basis = " gegenüber dem Vorjahr" if i.get("basis") == "Vorjahr" else ""
    text = f"Aktuell {_num(i['value'])}{unit}{basis}"
    if i.get("id") in RISE3 and i.get("change_3m") is not None:
        ch = i["change_3m"]
        unit3 = " Prozentpunkte"
        text += (f", {_num(abs(ch))}{unit3} {'mehr' if ch > 0 else 'weniger'} als vor drei Monaten" if abs(ch) >= 0.005
                 else ", so viel wie vor drei Monaten")
    return text + "."


def indicator(i: dict) -> str:
    """Two to four sentences: what it is, the reading, what the zone means, and the trend."""
    texts = TEXTS.get(i.get("id"))
    if not texts or i.get("value") is None:
        return ""
    if i.get("stale"):
        return f"{texts[0]} Die letzten Daten sind zu alt und werden nicht bewertet."
    parts = [texts[0], _reading(i)]
    z = ZONE_INDEX.get(i.get("zone"))
    if z is not None:
        text = texts[1 + z]
        if isinstance(text, tuple):
            text = text[0] if i["value"] >= TARGETS.get(i["id"], 0) else text[1]
        parts.append(text)
    if i.get("id") in MOVES and i.get("change_3m") and z:
        parts.append(MOVES[i["id"]][0 if i["change_3m"] > 0 else 1])
    if i.get("trend") in TREND_TEXT:
        parts.append(TREND_TEXT[i["trend"]])
    return " ".join(parts)


def _drivers(indicators: list[dict], n: int) -> str:
    hot = sorted((i for i in indicators if i.get("zone") in ("gelb", "rot") and i.get("score") is not None),
                 key=lambda i: -i["score"])[:n]
    return "; ".join(f"{i['name']} {i['score']}" for i in hot)


def group(g: dict, indicators: list[dict]) -> str:
    z = ZONE_INDEX.get(g.get("zone"))
    if z is None:
        return ""
    parts = [f"{g['group']}: {g['score']} von 100. {GROUP_TEXTS[g['group']][z]}"]
    drivers = _drivers([i for i in indicators if i.get("group") == g["group"]], 2)
    if drivers:
        parts.append(f"Am wärmsten: {drivers}.")
    if g.get("trend") in TREND_TEXT:
        parts.append(TREND_TEXT[g["trend"]])
    return " ".join(parts)


def temperature(c: dict) -> str:
    z = ZONE_INDEX.get(c.get("temperature_zone"))
    if z is None:
        return ""
    parts = [f"Makro-Temperatur {c['temperature']} von 100. {TEMPERATURE_TEXTS[z]}"]
    drivers = _drivers(c.get("indicators") or [], 3)
    if drivers:
        parts.append(f"Am stärksten wärmen: {drivers}.")
    if c.get("temperature_trend") in TREND_TEXT:
        parts.append(TREND_TEXT[c["temperature_trend"]])
    elif c.get("temperature_trend") == "gleich":
        parts.append("Gegenüber dem Vormonat kaum verändert.")
    return " ".join(parts)


def annotate(c: dict) -> dict:
    """Adds `comment` to each indicator and group and `temperature_comment` to the compass, in place."""
    for i in c.get("indicators") or []:
        i["comment"] = indicator(i)
    for g in c.get("groups") or []:
        g["comment"] = group(g, c.get("indicators") or [])
    c["temperature_comment"] = temperature(c)
    for reg, r in (c.get("regions") or {}).items():
        mine = [i for i in c.get("indicators") or [] if i.get("region") in (reg, "Global")]
        for g in r.get("groups") or []:
            g["comment"] = group(g, mine)
        r["temperature_comment"] = temperature({**r, "indicators": mine})
    return c
