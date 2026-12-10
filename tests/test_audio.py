import unittest
from types import SimpleNamespace

from depot import audio
from depot.config import Instrument

BENCH, SAP = "IE00B4L5Y983", "DE0007164600"
UNIVERSE = {BENCH: Instrument(BENCH, "iShares Core MSCI World", "etf", True),
            SAP: Instrument(SAP, "SAP", "stock", False)}


def facts(**extra):
    f = {"tldr": ["Depot ruhig; Fed am 17.12."], "equity": 10234.56, "today": 0.0041, "since_start": -0.012,
         "benchmark": 0.021, "level": "ok", "status": "normal",
         "positions": [{"name": "iShares Core MSCI World", "weight": 0.95}, {"name": "SAP", "weight": 0.03}],
         "done": [{"side": "buy", "qty": 2, "isin": SAP}], "pending": [], "watch": ["Termin am 2026-12-17"],
         "medien": []}
    f.update(extra)
    return f


class SpeakTest(unittest.TestCase):
    def test_signs_units_and_ranges(self):
        self.assertEqual(audio.speak("Cloudflare −6,25 %, Leitzins 4,00–4,25 %"),
                         "Cloudflare minus 6,25 Prozent, Leitzins 4,00 bis 4,25 Prozent")
        self.assertEqual(audio.speak("+1,2 % auf 9.959,96 €"), "plus 1,2 Prozent auf 9.959,96 Euro")
        self.assertEqual(audio.speak("Kursziel 190 $, Börsenwert 4 Bio. $"),
                         "Kursziel 190 Dollar, Börsenwert 4 Billionen Dollar")

    def test_dates_and_abbreviations(self):
        self.assertEqual(audio.speak("EZB am 17.12. bzw. 2027-01-28"),
                         "EZB am 17. Dezember beziehungsweise 28. Januar 2027")
        self.assertEqual(audio.speak("Zahlen für Q3, z. B. Umsatz"), "Zahlen für drittes Quartal, zum Beispiel Umsatz")
        self.assertEqual(audio.speak("Kurs 9.959"), "Kurs 9.959")              # thousands are no date

    def test_links_domains_and_brackets_go(self):
        self.assertEqual(audio.speak("Fed hebt an (federalreserve.gov, einstimmig) [Quelle](https://x.example/a)"),
                         "Fed hebt an, einstimmig, Quelle")
        self.assertEqual(audio.speak("Doppelgänger Folge #621; S&P 500"), "Doppelgänger Folge 621, S und P 500")


class ScriptTest(unittest.TestCase):
    def test_daily_order_and_numbers_from_the_report(self):
        order = SimpleNamespace(side="sell", qty=1, isin=SAP)
        text = audio.script("2026-12-10", facts(pending=[order]), {"summary": "Lage ruhig."}, UNIVERSE, BENCH, False)
        self.assertTrue(text.startswith("Guten Morgen. Hier ist Metis mit dem Briefing zum Handelstag am Donnerstag, "
                                        "10. Dezember."))
        self.assertIn("Kurz gesagt. Depot ruhig, Fed am 17. Dezember.", text)
        self.assertIn("Das Depot steht bei 10.235 Euro, plus 0,4 Prozent zum Vortag. Seit dem Start sind es "
                      "minus 1,2 Prozent, der Maßstab plus 2,1 Prozent. Einzelwerte im Depot: SAP mit 3,0 Prozent.", text)
        self.assertIn("Heute ausgeführt: Kauf von 2 Stück SAP.", text)
        self.assertIn("Für den nächsten Handelstag geplant: Verkauf von 1 Stück SAP.", text)
        self.assertIn("Die Lage. Lage ruhig.", text)
        self.assertIn("Im Blick. Termin am 17. Dezember 2026.", text)
        self.assertTrue(text.rstrip().endswith("Das ist keine Anlageberatung."))
        self.assertLess(text.index("Kurz gesagt"), text.index("Das Depot steht"))

    def test_short_outlook_replaces_the_watch_list_and_week_close_adds_the_week(self):
        decision = {"kurzfassungen": {"korridor": "Fed am 17.12.", "asien": "Japan fester.", "makro": "Kühler.",
                                      "hyperion": "Rüstung vorn.", "regionen": {"us": "x"}},
                    "review": {"conclusion": "Weiter im Benchmark."}}
        daily = audio.script("2026-12-10", facts(), decision, UNIVERSE, BENCH, False)
        self.assertNotIn("Im Blick.", daily)
        self.assertIn("Asien. Japan fester.", daily)
        self.assertIn("Kursverlauf und Termine. Fed am 17. Dezember.", daily)
        self.assertLess(daily.index("Asien."), daily.index("Kursverlauf"))
        self.assertNotIn("Makro-Lage", daily)
        self.assertNotIn("Fazit der Woche", daily)
        friday = audio.script("2026-12-11", facts(), decision, UNIVERSE, BENCH, True)
        self.assertIn("Makro-Lage der Woche. Kühler.", friday)
        self.assertIn("Trends in den Branchen. Rüstung vorn.", friday)
        self.assertIn("Das Fazit der Woche von Mnemosyne. Weiter im Benchmark.", friday)

    def test_status_and_media(self):
        media = [{"lead": "Kanal A: ", "title": "Neu", "url": "", "tail": ""},
                 {"lead": "Was Metis mitnimmt – Kanal A: ", "title": "", "url": "", "tail": "Chips teuer."},
                 {"lead": "Was Metis mitnimmt – Kanal A: ", "title": "", "url": "", "tail": "Zinsen hoch."}]
        text = audio.script("2026-12-10", facts(level="bad", status="GESTOPPT – nur du kannst den Stopp aufheben",
                                                medien=media), {}, UNIVERSE, BENCH, False)
        self.assertIn("Achtung, Status: GESTOPPT, nur du kannst den Stopp aufheben.", text)
        self.assertIn("Aus Videos und Podcasts. Kanal A: Chips teuer. Zinsen hoch.", text)
        self.assertIn("Neu erschienen ist eine Folge in den beobachteten Kanälen.", text)
