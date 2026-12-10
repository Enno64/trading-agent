from depot import rangliste as rl
from tests.support import TempRoot

WATCH = """# Watchlist

## Kandidat

| Wert | ISIN | Prüfpunkte dafür (belegt) | Gegen / offen | Auslöser für den Kauf | Nächster Termin |
|---|---|---|---|---|---|
| Gamma | DE000GAMMA00 | 1, 2 | – | Kauf nach Plan | Q4 28.01.2027 |

## Beobachten

| Wert | ISIN | Prüfpunkte dafür (belegt) | Gegen / offen | Auslöser für „Kandidat“ | Nächster Termin |
|---|---|---|---|---|---|
| Alpha | DE000ALPHA00 | 3, 4; 2 teilweise | teuer | Bewertung belegt | – |
| Beta | DE000BETA000 | 3 und 4 nur teilweise | – | Zahlen | – |
| Delta | DE000DELTA00 | 4 nur teilweise; 1 teilweise (EV/EBITDA unter 5-Jahres-Spanne, FMP 08.12.) | – | FCF | – |
| Epsilon | DE000EPSIL00 | – | – | alles | – |

## Kein Kandidat

| Wert | ISIN | Grund | Neu prüfen | Analyse |
|---|---|---|---|---|
| Omega | DE000OMEGA00 | zu teuer | später | – |
"""


class RanglisteTest(TempRoot):
    def setUp(self):
        super().setUp()
        w = self.root / "research" / "watchlist.md"
        w.parent.mkdir(parents=True, exist_ok=True)
        w.write_text(WATCH, encoding="utf-8")

    def test_points_read_backed_and_partial(self):
        self.assertEqual(rl.points("3, 4; 2 teilweise"), ([3, 4], [2]))
        self.assertEqual(rl.points("3 und 4 nur teilweise"), ([], [3, 4]))
        self.assertEqual(rl.points("4 nur teilweise; 1 teilweise (EV/EBITDA unter 5-Jahres-Spanne, FMP 08.12.)"),
                         ([], [1, 4]))
        self.assertEqual(rl.points("–"), ([], []))
        self.assertEqual(rl.points("2, 4"), ([2, 4], []))

    def test_order_stage_points_then_tailwind(self):
        scout = {"sectors": [{"key": "ki", "name": "KI", "tailwind": {"value": 90, "complete": True},
                              "stocks": [{"isin": "DE000DELTA00"}]},
                             {"key": "energie", "name": "Energie", "tailwind": {"value": 20, "complete": False},
                              "stocks": [{"isin": "DE000BETA000"}]}]}
        b = rl.build(scout)
        self.assertEqual([x["name"] for x in b["top"]], ["Gamma", "Alpha", "Delta", "Beta", "Epsilon"])
        self.assertEqual((b["candidates"], b["eligible"], b["analysed"]), (1, 5, 6))
        delta = b["top"][2]
        self.assertEqual((delta["score"], delta["tailwind"], delta["rank"]), (1.0, 90, 3))
        self.assertIn("Rückenwind KI 90", delta["reason"])
        self.assertIn("(vorläufig)", b["top"][3]["reason"])
        self.assertIn("kein Hyperion-Bereich", b["top"][1]["reason"])
        self.assertEqual(b["top"][1]["next"], "Bewertung belegt")

    def test_save_replaces_same_day(self):
        b = rl.build(None)
        rl.save("2026-12-11", b)
        rl.save("2026-12-11", b)
        rows = rl.path().read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(rows), 1 + len(b["top"]))
        self.assertTrue(rl.lines(b)[0].startswith("Rangliste (nur Übersicht, kein Kaufsignal): 1 Kandidat vorn"))
