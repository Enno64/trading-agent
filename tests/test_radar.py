import json

from depot import radar
from depot.config import Instrument
from tests.support import TempRoot


def market(mid, q, p, url, volume=2_000_000, end="2026-12-20T00:00:00Z"):
    return {"id": mid, "question": q, "outcomes": ["Yes", "No"], "prices": [p, round(1 - p, 3)],
            "volume": volume, "updated": "", "end": end, "url": f"https://polymarket.com/event/{url}"}


class RadarTest(TempRoot):
    def setUp(self):
        super().setUp()
        self.universe = {"X": Instrument("US0378331005", "Apple", "stock"), "Y": Instrument("IE00B4L5Y983", "ETF", "etf")}

    def curate(self, events):
        p = self.root / "research" / "radar.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"events": events}), encoding="utf-8")

    def test_guesses_sector_relevance_and_ring(self):
        snap = {"date": "2026-12-01", "markets": [
            market("1", "Will the Fed cut rates by 25 bps in December?", 0.4, "fed-dec"),
            market("2", "Will Apple be the largest company by market cap?", 0.6, "largest", end="2027-02-15T00:00:00Z"),
            market("3", "Will China invade Taiwan by 2027?", 0.1, "taiwan", end="2027-08-01T00:00:00Z"),
            market("4", "Will Smith win the mayor election?", 0.5, "mayor")]}
        rows = {r["slug"]: r for r in radar.events(snap, None, {}, radar.stock_names(self.universe))}
        self.assertEqual((rows["fed-dec"]["sector"], rows["fed-dec"]["relevance"], rows["fed-dec"]["ring"]),
                         ("Notenbanken & Zinsen", "hoch", 0))
        self.assertEqual((rows["largest"]["sector"], rows["largest"]["relevance"], rows["largest"]["ring"]),
                         ("Tech, KI & Unternehmen", "hoch", 1))
        self.assertEqual((rows["taiwan"]["sector"], rows["taiwan"]["relevance"], rows["taiwan"]["ring"]),
                         ("Geopolitik & Konflikte", "hoch", 2))
        self.assertEqual(rows["mayor"]["relevance"], "niedrig")
        shown = [r["slug"] for r in radar.select(list(rows.values()))]
        self.assertNotIn("mayor", shown)                                   # not classified, not important
        self.assertIn("mayor", [r["slug"] for r in radar.uncurated(list(rows.values()))])

    def test_curation_events_moves_and_filters(self):
        self.curate({"fed-dec": {"title": "Fed senkt im Dezember", "sector": "Notenbanken & Zinsen", "relevance": "hoch",
                                 "note": "Worum es geht.", "reason": "Warum es zählt.",
                                 "market": "Will the Fed cut rates by 25 bps in December?"},
                     "sure": {"title": "Fast sicher", "sector": "Politik & Regierungen", "relevance": "mittel",
                              "note": "a", "reason": "b"},
                     "gone": {"hide": True, "reason": "doppelt"}})
        before = {"date": "2026-11-24", "markets": [market("1", "Will the Fed cut rates by 25 bps in December?", 0.2, "fed-dec"),
                                                    market("1b", "Will the Fed hold rates in December?", 0.75, "fed-dec")]}
        snap = {"date": "2026-12-01", "markets": [
            market("1", "Will the Fed cut rates by 25 bps in December?", 0.45, "fed-dec"),
            market("1b", "Will the Fed hold rates in December?", 0.5, "fed-dec"),
            market("5", "Will the sun rise?", 0.99, "sure"),
            market("6", "Will the Fed hike in December?", 0.3, "gone"),
            market("7", "Old fed question?", 0.5, "past", end="2026-11-01T00:00:00Z"),
            market("8", "Small fed question?", 0.5, "small", volume=50_000)]}
        rows = radar.build(snap, before, self.universe)
        self.assertEqual([r["slug"] for r in rows], ["fed-dec"])            # sure: extreme; gone: hidden; past; small
        r = rows[0]
        self.assertEqual(r["title"], "Fed senkt im Dezember")
        self.assertEqual(r["p"], 0.45)                                       # the pinned market, not the most likely
        self.assertEqual(r["change_7d"], 0.25)
        self.assertTrue(r["moved"])
        self.assertEqual(r["volume"], 4_000_000)
        self.assertIn("Will the Fed hold rates in December? 50 %", r["others"])
        self.assertEqual(radar.problems(radar.load_curation()), [])

    def test_bad_curation_is_reported(self):
        self.curate({"x": {"title": "T" * 60, "sector": "Sport", "relevance": "egal", "note": "siehe https://x.y",
                           "reason": ""}})
        bad = " | ".join(radar.problems(radar.load_curation()))
        for word in ("title länger", "sector", "relevance", "note darf keine Links", "reason fehlt"):
            self.assertIn(word, bad)


class StockNameTest(TempRoot):
    def test_generic_first_words_need_the_second(self):
        u = {"a": Instrument("IL0010824113", "Check Point Software", "stock"),
             "b": Instrument("US22788C1053", "CrowdStrike", "stock"), "c": Instrument("IE00BYPLS672", "Cyber ETF", "etf")}
        self.assertEqual(radar.stock_names(u), ["check point", "crowdstrike"])
        u["d"] = Instrument("US46120E6023", "Intuitive Surgical", "stock")
        u["e"] = Instrument("DE0005557508", "Deutsche Telekom", "stock")
        self.assertEqual(radar.stock_names(u), ["check point", "crowdstrike", "deutsche telekom", "intuitive surgical"])
