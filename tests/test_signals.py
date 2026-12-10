import json
import unittest

from depot import macro, polymarket, signale
from tests.support import TempRoot


def monthly(start_value, step, months=16, first="2025-08-01"):
    y, m = map(int, first.split("-")[:2])
    rows = []
    for i in range(months):
        mm, yy = (m - 1 + i) % 12 + 1, y + (m - 1 + i) // 12
        rows.append((f"{yy:04d}-{mm:02d}-01", start_value + step * i))
    return rows


class MacroTest(unittest.TestCase):
    def test_phase_and_light_from_trends(self):
        data = {
            "INDPRO": [(d, v) for d, v in monthly(100, 0.1)],          # growth accelerating slightly
            "PAYEMS": [(d, 1000 + 2 * i * i) for i, (d, _) in enumerate(monthly(0, 0))],
            "UNRATE": monthly(4.5, -0.05),
            "CPIAUCSL": [(d, 300 + 3 * i - 0.15 * i * i) for i, (d, _) in enumerate(monthly(0, 0))],  # inflation slowing
            "BAMLH0A0HYM2": monthly(3.0, 0.0),
            "VIXCLS": monthly(15, 0.0),
            "T10Y2Y": monthly(0.5, 0.0),
        }
        r = macro.compass("2026-11-30", data)
        self.assertEqual(r["growth"], "steigt")
        self.assertEqual(r["inflation"], "fällt")
        self.assertEqual(r["phase"], "Aufschwung bei sinkender Inflation")
        self.assertEqual(r["light"], "grün")

    def test_stress_turns_the_light_red_and_stale_series_are_ignored(self):
        data = {"VIXCLS": monthly(20, 1.0, first="2025-09-01"), "BAMLH0A0HYM2": monthly(3.0, 0.0, first="2025-09-01"),
                "UNRATE": monthly(4.0, 1.0, first="2022-01-01")}   # ends 2023: stale
        r = macro.compass("2026-12-01", data)
        self.assertEqual(r["light"], "rot")                            # VIX above 30
        self.assertIn("UNRATE", r["stale"])
        self.assertEqual(r["growth"], "seitwärts")


    def test_temperature_scale_zones_and_trend(self):
        self.assertEqual(macro._score("VIXCLS", {"value": 20, "ch3": 0, "pct3": 0}), 33)       # edge of green
        self.assertEqual(macro._score("VIXCLS", {"value": 30, "ch3": 0, "pct3": 0}), 66)       # edge of yellow
        self.assertEqual(macro._score("VIXCLS", {"value": 80, "ch3": 0, "pct3": 0}), 100)      # capped
        self.assertEqual(macro._score("CPIAUCSL", {"value": 2.0, "ch3": 0, "pct3": 0}), 0)    # on target
        self.assertEqual(macro._score("CPIAUCSL", {"value": 0.0, "ch3": 0, "pct3": 0}),       # too low is as bad as
                         macro._score("CPIAUCSL", {"value": 4.0, "ch3": 0, "pct3": 0}))       # too high
        self.assertEqual([macro.zone(x) for x in (0, 33, 34, 66, 67)], ["grün", "grün", "gelb", "gelb", "rot"])
        self.assertEqual(macro.trend(40, 30), "schlechter")
        self.assertEqual(macro.trend(30, 40), "besser")
        self.assertEqual(macro.trend(32, 30), "gleich")

    def test_compass_has_temperature_groups_and_history(self):
        rows = [(f"{2024 + (m - 1) // 12:04d}-{(m - 1) % 12 + 1:02d}-01", 15.0 + (10 if m > 35 else 0))
                for m in range(1, 37)]                                   # VIX jumps from 15 to 25 on 1 Dec 2026
        r = macro.compass("2026-12-01", {"VIXCLS": rows})
        stress = next(g for g in r["groups"] if g["group"] == "Stress")
        self.assertEqual(stress["score"], r["temperature"])            # only one group has data
        self.assertEqual(stress["zone"], "gelb")
        self.assertEqual(r["temperature_trend"], "schlechter")
        self.assertEqual(len(r["history"]), macro.HISTORY_MONTHS + 1)
        self.assertEqual(r["history"][-1]["temperature"], r["temperature"])
        self.assertIsNone(r["history"][0]["Wachstum"])

    def test_lay_comments_follow_the_zone_and_direction(self):
        from depot import macro_text
        base = {"id": "CPIAUCSL", "name": "US-Inflation", "group": "Inflation", "unit": "%", "basis": "Vorjahr",
                "stale": False, "change_3m": 0.5}
        hot = macro_text.indicator({**base, "value": 4.1, "zone": "rot", "trend": "schlechter", "score": 71})
        self.assertIn("Aktuell 4,10 % gegenüber dem Vorjahr.", hot)
        self.assertIn("weit über dem Ziel", hot)
        self.assertIn("verschlechtert", hot)
        cold = macro_text.indicator({**base, "value": -0.5, "zone": "rot", "trend": "gleich", "score": 80})
        self.assertIn("kaum noch oder fallen", cold)
        self.assertNotIn("Vormonat", cold)
        self.assertIn("zu alt", macro_text.indicator({**base, "value": 3.0, "stale": True}))
        rate = macro_text.indicator({"id": "DGS2", "unit": "%", "basis": "Stand", "value": 4.74, "change_3m": 0.4,
                                     "zone": "gelb", "stale": False})
        self.assertIn("0,40 Prozentpunkte mehr als vor drei Monaten", rate)
        c = macro_text.annotate({"temperature": 70, "temperature_zone": "rot", "temperature_trend": "besser",
                                 "indicators": [{**base, "value": 4.1, "zone": "rot", "score": 71}],
                                 "groups": [{"group": "Inflation", "score": 71, "zone": "rot", "trend": "gleich"}]})
        self.assertIn("Viele Warnzeichen", c["temperature_comment"])
        self.assertIn("US-Inflation 71", c["temperature_comment"])
        self.assertIn("Inflation: 71 von 100", c["groups"][0]["comment"])
        self.assertTrue(c["indicators"][0]["comment"])

class PolymarketTest(TempRoot):
    def market(self, mid, q, price, volume=500_000):
        return {"id": mid, "question": q, "outcomes": '["Yes", "No"]',
                "outcomePrices": json.dumps([str(price), str(round(1 - price, 3))]), "volumeNum": volume,
                "events": [{"slug": f"ev-{mid}"}], "updatedAt": "2026-12-01T20:00:00Z", "endDate": "2026-12-31T00:00:00Z"}

    def test_filters_irrelevant_and_small_markets(self):
        parsed = polymarket.parse(today=polymarket.date(2026, 12, 1), markets=[self.market(1, "Fed rate cut in December?", 0.4),
                                   self.market(2, "Will Jesus Christ return before 2027?", 0.01),
                                   self.market(3, "US recession in 2027?", 0.3, volume=5_000),
                                   self.market(5, "Will JD Vance win the 2028 US Presidential Election?", 0.1)])
        self.assertEqual([m["id"] for m in parsed], ["1"])
        self.assertEqual(parsed[0]["url"], "https://polymarket.com/event/ev-1")

    def test_big_moves_against_last_week(self):
        polymarket.save("2026-11-24", polymarket.parse(today=polymarket.date(2026, 12, 1), markets=[self.market(1, "Fed rate cut in December?", 0.40),
                                                        self.market(4, "Tariffs on EU in 2026?", 0.50)]))
        snap = polymarket.save("2026-12-01", polymarket.parse(today=polymarket.date(2026, 12, 1), markets=[self.market(1, "Fed rate cut in December?", 0.55),
                                                               self.market(4, "Tariffs on EU in 2026?", 0.53)]))
        self.assertEqual(len(snap["movers"]), 1)
        self.assertEqual(snap["movers"][0]["since"], "2026-11-24")
        self.assertAlmostEqual(snap["movers"][0]["now"], 0.55)

    def test_crypto_markets_are_left_out(self):
        qs = ["Altcoin market cap dip to $150B before 2027?", "Will MetaMask launch a token by December 31, 2026?",
              "Will China unban Bitcoin by 2027?", "Bitcoin above $150k on December 31?",
              "Will DOGE cut $1 trillion in federal spending in 2026?", "Fed rate cut in December?",
              "Nvidia largest company by market cap end of 2026?", "Will China invade Taiwan by 2027?"]
        kept = [q for q in qs if polymarket._relevant(q)]
        self.assertEqual(kept, ["Fed rate cut in December?", "Nvidia largest company by market cap end of 2026?",
                                "Will China invade Taiwan by 2027?"])

    def test_expired_markets_are_left_out(self):
        old = {**self.market(6, "US x Iran ceasefire by November 22?", 0.95), "endDate": "2026-11-22T00:00:00Z"}
        self.assertEqual(polymarket.parse(today=polymarket.date(2026, 12, 2), markets=[old]), [])
        polymarket.save("2026-11-24", polymarket.parse(today=polymarket.date(2026, 11, 20), markets=[old]))
        crashed = {**old, "outcomePrices": json.dumps(["0.09", "0.91"])}
        snap = polymarket.save("2026-12-02", polymarket.parse(today=polymarket.date(2026, 11, 20), markets=[crashed]))
        self.assertEqual((snap["markets"], snap["movers"]), ([], []))     # no "move" from a deadline that passed


class SignaleTest(unittest.TestCase):
    def entry(self, i, p, outcome, kind="Nachrichtenagentur", market=None):
        return {"id": f"S{i}", "added": "2026-12-01", "claim": "X", "source": "Y", "source_type": kind,
                "probability": p, "market_probability": market, "check_by": "2026-12-10",
                "outcome": outcome, "resolved_on": "2026-12-10" if outcome is not None else None}

    def test_scores_and_due(self):
        entries = [self.entry(1, 0.8, True), self.entry(2, 0.2, False, "anonym", market=0.5), self.entry(3, 0.5, None)]
        self.assertEqual(signale.problems(entries), [])
        s = signale.scores(entries)
        self.assertEqual(s["resolved"], 2)
        self.assertAlmostEqual(s["brier_own"], 0.04)
        self.assertEqual(s["market"]["brier_market"], 0.25)
        self.assertEqual([e["id"] for e in signale.due(entries, "2026-12-10")], ["S3"])

    def test_vague_or_broken_entries_are_rejected(self):
        bad = {"id": "S9", "added": "2026-12-01", "claim": "", "source": "Forum", "source_type": "Bauchgefühl",
               "probability": 1.5, "check_by": "bald", "outcome": True}
        problems = signale.problems([bad])
        self.assertTrue(any("claim fehlt" in p for p in problems))
        self.assertTrue(any("source_type" in p for p in problems))
        self.assertTrue(any("probability" in p for p in problems))
        self.assertTrue(any("check_by" in p for p in problems))
        self.assertTrue(any("resolved_on" in p for p in problems))



class CouncilRecordTest(TempRoot):
    def test_members_are_read_from_the_table(self):
        p = self.root / "research" / "council.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# Investment Council\n\n## Regeln\n\n| Name | x |\n|---|---|\n| Nicht | x |\n\n"
                     "## Mitglieder\n\n| Name | Schwerpunkt |\n|---|---|\n| Howard Marks | Zyklen |\n"
                     "| Lyn Alden | Makro |\n\n## Mögliche Ergänzungen\n\n| Adam Tooze | x |\n", encoding="utf-8")
        self.assertEqual(signale.council_members(), ["Howard Marks", "Lyn Alden"])

    def test_record_per_member_and_unknown_names(self):
        base = {"added": "2026-11-01", "claim": "c", "source_type": "Council", "check_by": "2026-12-01",
                "probability": 0.6}
        entries = [
            {**base, "id": "a", "source": "Howard Marks", "outcome": True, "resolved_on": "2026-12-01"},
            {**base, "id": "b", "source": "Council: Howard Marks", "outcome": False, "resolved_on": "2026-12-01"},
            {**base, "id": "c", "source": "Howard Marks", "outcome": None},
            {**base, "id": "d", "source": "Lyn Alden", "outcome": None},
            {**base, "id": "e", "source": "Agentur", "source_type": "Nachrichtenagentur", "outcome": True,
             "resolved_on": "2026-12-01"},
        ]
        rows = {g["name"]: g for g in signale.by_member(entries)}
        self.assertEqual(set(rows), {"Howard Marks", "Lyn Alden"})
        hm = rows["Howard Marks"]
        self.assertEqual((hm["resolved"], hm["true"], hm["open"], hm["enough"]), (2, 1, 1, False))
        self.assertEqual(hm["brier"], 0.26)                  # (0.4² + 0.6²) / 2
        lines = signale.member_lines(entries)
        self.assertEqual(lines[0], "Howard Marks: 1 von 2 prüfbaren Aussagen eingetroffen, Brier unserer "
                                   "Schätzungen 0,26 (belastbar ab 20); 1 offen")
        self.assertEqual(lines[1], "Lyn Alden: noch keine Aussage aufgelöst; 1 offen")
        bad = signale.problems(entries, ["Howard Marks"])
        self.assertTrue(any(x.startswith("d: source 'Lyn Alden'") for x in bad))
        self.assertFalse(any(x.startswith(("a:", "b:", "e:")) for x in bad))
        self.assertEqual(signale.problems(entries), [])     # without a member list no name check


if __name__ == "__main__":
    unittest.main()
