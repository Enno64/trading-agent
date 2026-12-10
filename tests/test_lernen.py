import json

from depot import lernen
from tests.support import TempRoot


def view(d, kind, direction, hit, expected, key=None):
    return {"date": d, "key": key or kind, "kind": kind, "direction": direction, "n": 1, "hits": int(hit),
            "hit": hit, "expected": expected}


class RecordTest(TempRoot):
    def test_groups_by_kind_and_direction_need_enough_cases(self):
        rs = [view(f"2026-12-{10 + i:02d}", "Fed", "neutral", i % 2 == 0, 0.7) for i in range(4)]
        rs += [view("2026-12-20", "Quartalszahlen", "positiv", True, 0.55, key="NVDA"),
               {**view("2027-01-30", "US-CPI", "negativ", False, 0.4), "n": 0, "hits": 0}]   # not measured yet
        kinds = {g["group"]: g for g in lernen.by_kind(rs)}
        self.assertEqual((kinds["alle"]["n"], kinds["alle"]["hits"]), (5, 3))
        self.assertEqual((kinds["Fed"]["n"], kinds["Fed"]["hits"], kinds["Fed"]["expected"]), (4, 2, 2.8))
        self.assertIn("Quartalszahlen NVDA", kinds)
        self.assertNotIn("US-CPI", kinds)                               # nothing measured, no row
        self.assertFalse(kinds["Fed"]["enough"])
        self.assertIn("zu wenig Daten (ab 20)", lernen.group_line(kinds["Fed"]))
        dirs = {g["group"]: g["n"] for g in lernen.by_direction(rs)}
        self.assertEqual(dirs, {"positiv": 1, "neutral": 4})

    def test_calibration_buckets(self):
        es = [{"probability": 0.1, "outcome": False, "source_type": "Analyst"},
              {"probability": 0.15, "outcome": True, "source_type": "Analyst"},
              {"probability": 0.9, "outcome": True, "source_type": "Prognosemarkt"},
              {"probability": 0.5, "outcome": None, "source_type": "Analyst"}]             # still open
        cal = lernen.calibration(es)
        alle = cal[0]
        self.assertEqual((alle["source_type"], alle["n"]), ("alle", 3))
        low = alle["buckets"][0]
        self.assertEqual((low["bucket"], low["n"], low["rate"], low["p_mean"]), ("0–20 %", 2, 0.5, 0.125))
        self.assertEqual([c["source_type"] for c in cal[1:]], ["Analyst", "Prognosemarkt"])

    def test_effect_before_and_after_adoption(self):
        rs = [view("2026-12-10", "US-CPI", "neutral", False, 0.7), view("2027-01-13", "US-CPI", "negativ", True, 0.45),
              view("2027-02-11", "US-CPI", "neutral", True, 0.7)]
        lesson = {"id": "cpi", "status": "angenommen", "decided_on": "2027-01-01", "scope": "einschaetzungen:US-CPI"}
        e = lernen.effects([lesson], rs, [])[0]
        self.assertEqual((e["before"]["n"], e["before"]["hits"]), (1, 0))
        self.assertEqual((e["after"]["n"], e["after"]["hits"], e["after"]["expected"]), (2, 2, 1.15))
        open_ = lernen.effects([{**lesson, "status": "vorgeschlagen"}], rs, [])[0]
        self.assertNotIn("before", open_)                               # proposals are not measured yet

    def test_register_and_review_checks(self):
        ok = {"id": "a", "added": "2026-12-11", "observation": "neutral trifft wie die Daumenregel",
              "change": "nur mit Beleg neutral", "kind": "Arbeitsweise", "status": "angenommen",
              "decided_on": "2026-12-11", "check_by": "2027-03-01", "scope": "richtung:neutral"}
        self.assertEqual(lernen.problems([ok]), [])
        bad = " | ".join(lernen.problems([ok, {**ok, "kind": "Laune", "status": "angenommen", "decided_on": "",
                                               "scope": "wetter:heute", "change": "siehe https://x"}]))
        for word in ("id doppelt", "kind", "decided_on fehlt", "scope", "ohne Links"):
            self.assertIn(word, bad)
        many = [{"observation": "o", "change": "c", "kind": "Regel", "check_by": "2027-03-01"}] * 4
        self.assertIn("höchstens 3", " ".join(lernen.review_problems(many)))
        self.assertEqual(lernen.review_problems(None), [])

    def test_overview_reads_the_register(self):
        (self.root / "research").mkdir(parents=True, exist_ok=True)
        (self.root / "research" / "lektionen.json").write_text(json.dumps({"entries": [
            {"id": "r1", "added": "2026-12-11", "observation": "o", "change": "c", "kind": "Regel",
             "status": "vorgeschlagen", "check_by": "2027-03-01", "scope": "allgemein"}]}), encoding="utf-8")
        lr = lernen.overview("2026-12-11")
        self.assertEqual(lr["waiting"], ["r1"])
        self.assertEqual(lr["kinds"][0]["group"], "alle")
