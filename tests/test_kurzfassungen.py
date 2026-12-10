import unittest

from depot import kurzfassungen, macro, report, watchlist


class KurzfassungenTest(unittest.TestCase):
    def test_problems(self):
        self.assertEqual(kurzfassungen.problems({}), [])
        ok = {"kurzfassungen": {"gold_bitcoin": "Gold hält sich, Bitcoin fällt weiter.",
                                "regionen": {"eu": "Europa: Inflation zu hoch."}}}
        self.assertEqual(kurzfassungen.problems(ok), [])
        bad = {"kurzfassungen": {"wetter": "x", "asien": "Siehe https://example.org", "radar": "",
                                 "makro": "x" * 700, "regionen": {"mars": "y"}}}
        msgs = " | ".join(kurzfassungen.problems(bad))
        for part in ("kurzfassungen.wetter", "keine Links", "radar: Text fehlt", "höchstens 600", "regionen.mars"):
            self.assertIn(part, msgs)

    def test_latest_takes_newest_per_area(self):
        ds = [{"date": "2026-12-10", "kurzfassungen": {"asien": "neu", "regionen": {"us": "USA neu"}}},
              {"date": "2026-12-09", "kurzfassungen": {"asien": "alt", "makro": "Makro alt"}}]
        got = kurzfassungen.latest(ds)
        self.assertEqual(got["asien"], {"text": "neu", "date": "2026-12-10"})
        self.assertEqual(got["makro"]["date"], "2026-12-09")
        self.assertEqual(got["regionen"]["us"]["text"], "USA neu")


class WatchlistParseTest(unittest.TestCase):
    def test_parse(self):
        md = """# Watchlist

Stand: heute

**Lage:** Kein Kandidat.

## Beobachten

| Wert | ISIN | Kurz gesagt | Prüfpunkte dafür (belegt) | Analyse |
|---|---|---|---|---|
| SAP | DE0007164600 | Solide, aber teuer. | 4 | [Analyse](analysen/DE0007164600-sap.md) |

Hinweis unter der Tabelle.

## ETFs

Benchmark ist der MSCI World.
- **Punkt:** eins
"""
        doc = watchlist.parse(md, "https://github.com/x/y")
        self.assertEqual(doc["lage"], "Kein Kandidat.")
        self.assertEqual(doc["intro"], ["Stand: heute"])
        b = doc["sections"][0]
        self.assertEqual(b["stage"], "Beobachten")
        row = b["rows"][0]
        self.assertEqual((row["name"], row["isin"], row["kurz"]), ("SAP", "DE0007164600", "Solide, aber teuer."))
        self.assertEqual(row["analysis"], "https://github.com/x/y/blob/main/research/analysen/DE0007164600-sap.md")
        self.assertEqual(b["text"], ["Hinweis unter der Tabelle."])
        self.assertEqual(doc["sections"][1]["text"], ["Benchmark ist der MSCI World.", "- **Punkt:** eins"])
        self.assertEqual(watchlist.parse(md)["sections"][0]["rows"][0]["analysis"], "")


class LinksTest(unittest.TestCase):
    def test_links_become_quelle(self):
        t = "Fed erhöht (https://www.federalreserve.gov/x.htm). Mehr: https://a.example/b, danach."
        self.assertEqual(report.md_links(t), "Fed erhöht [Quelle](https://www.federalreserve.gov/x.htm). Mehr: "
                                             "[Quelle](https://a.example/b), danach.")
        h = report.html_links("A <b> https://a.example/c.")
        self.assertIn("A &lt;b&gt;", h)
        self.assertIn('<a href="https://a.example/c" style="color:#1f5f8b;">Quelle</a>.', h)


class MacroRegionTest(unittest.TestCase):
    def test_regions_use_own_and_global_series(self):
        months = [f"2025-{m:02d}-01" for m in range(1, 13)] + [f"2026-{m:02d}-01" for m in range(1, 12)]
        flat = lambda v: [(d, v) for d in months]
        data = {"CPIAUCSL": [(d, 100 + i) for i, d in enumerate(months)], "CP0000EZ19M086NEST": flat(100.0),
                "DCOILBRENTEU": flat(80.0), "LRUNTTTTJPM156S": flat(2.5)}
        c = macro.compass("2026-11-15", data)
        self.assertEqual(macro.region("CPIAUCSL"), "US")
        self.assertEqual({i["id"]: i["region"] for i in c["indicators"]}["DCOILBRENTEU"], "Global")
        eu = {g["group"]: g["score"] for g in c["regions"]["EU"]["groups"]}
        self.assertIsNotNone(eu["Inflation"])           # euro-area inflation
        self.assertIsNone(eu["Wachstum"])                 # no EU growth series in this test
        asia = {g["group"]: g["score"] for g in c["regions"]["Asien"]["groups"]}
        self.assertIsNone(asia["Inflation"])
        self.assertIsNotNone(asia["Stress"])              # Brent counts everywhere
        self.assertEqual(len(c["regions"]["US"]["history"]), macro.HISTORY_MONTHS + 1)


if __name__ == "__main__":
    unittest.main()
