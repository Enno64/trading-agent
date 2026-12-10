import io
import json
import math
import zipfile
from datetime import date, timedelta

from depot import prognosen as pg
from tests.support import TempRoot


def monthly(start: str, values):
    y, m = int(start[:4]), int(start[5:7])
    out = []
    for v in values:
        out.append((f"{y}-{m:02d}-01", float(v)))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def daily(start: str, values):
    d, out = date.fromisoformat(start), []
    for v in values:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append((d.isoformat(), float(v)))
        d += timedelta(days=1)
    return out


class ModelTest(TempRoot):
    def test_nyfed_matches_the_published_value(self):
        # October 2026 in the NY Fed file: 10y 5.13, 3m 4.05 (discount basis) -> 12.4158 % for October 2027
        spread = 5.13 - pg.bond_equivalent(4.05)
        self.assertAlmostEqual(spread, 0.9812774529243127, places=12)
        self.assertAlmostEqual(pg.nyfed_probability(spread), 0.12415814430091168, places=12)

    def test_recession_12m_and_its_track(self):
        gs10 = monthly("2000-01", [3.0] * 24 + [2.0] * 12)
        tb3 = monthly("2000-01", [2.0] * 24 + [3.5] * 12)                  # inverted in the third year
        rec = monthly("2000-01", [0] * 36 + [1] * 12 + [0] * 24)           # a recession a year after inversion
        r = pg.recession_12m(gs10, tb3, rec)
        self.assertEqual((r["as_of"], r["target"]), ("2002-12", "2003-12"))
        self.assertGreater(r["value"], 50)
        self.assertLess(r["track"]["brier"], r["track"]["brier_base"])    # the curve beat the base rate here

    def test_gdpnow_error_against_the_official_number(self):
        g = pg.gdpnow(monthly("2025-01", [2.0, 0, 0, 3.0, 0, 0, 1.0])[::3], [("2025-01-01", 1.0), ("2025-04-01", 2.0)])
        self.assertEqual((g["value"], g["as_of"], g["track"]["n"], g["track"]["mae"]), (1.0, "Q3 2025", 2, 1.0))

    def test_cleveland_skips_a_month_that_was_never_reported(self):
        def chart(ym, now, actual):
            return {"chart": {"subcaption": ym, "_comment": "2026-12-03 00:00"}, "dataset": [
                {"seriesname": "CPI Inflation", "data": [{"value": ""}, {"value": str(now)}]},
                {"seriesname": "Core CPI Inflation", "data": [{"value": "0.2"}]},
                {"seriesname": "Actual CPI Inflation", "data": [{"value": "" if actual is None else str(actual)}]}]}
        doc = [chart("2026-8", 0.3, 0.4), chart("2026-9", 0.2, None), chart("2026-10", 0.5, 0.3),
               chart("2026-11", 0.1, None), chart("2026-12", 0.4, None)]
        i = pg.inflation(doc, None)
        self.assertEqual((i["month"], i["value"], [x["month"] for x in i["later"]]), ("2026-11", 0.1, ["2026-12"]))
        self.assertEqual(i["track"]["n"], 2)
        self.assertAlmostEqual(i["track"]["mae"], 0.15)
        self.assertAlmostEqual(i["track"]["mae_naive"], 0.1)

    def test_atlanta_workbook_and_track(self):
        buf = io.BytesIO()
        rows = [["date", "reference_start", "target_range", "field", "value"]]
        serial = lambda d: str((date.fromisoformat(d) - date(1899, 12, 30)).days)
        rows += [["2026-01-07", serial("2026-03-18"), "375bps - 400bps", "Prob: hike", "80"],
                 ["2026-01-07", serial("2026-03-18"), "375bps - 400bps", "Prob: cut", "5"],
                 ["2026-01-07", serial("2026-03-18"), "375bps - 400bps", "Rate: mean", "405"]]
        cells = "".join("<row>" + "".join(f'<c t="inlineStr"><v>{v}</v></c>' if False else f"<c><v>{v}</v></c>" for v in r)
                        + "</row>" for r in rows[1:])
        strings = ["date", "reference_start", "target_range", "field", "value", "375bps - 400bps", "Prob: hike",
                   "Prob: cut", "Rate: mean", "2026-01-07"]
        idx = {s: i for i, s in enumerate(strings)}
        def cell(v):
            return f'<c t="s"><v>{idx[v]}</v></c>' if v in idx else f"<c><v>{v}</v></c>"
        sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                 + "".join("<row>" + "".join(cell(v) for v in r) + "</row>" for r in rows) + "</sheetData></worksheet>")
        sst = ('<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("xl/sharedStrings.xml", sst)
            z.writestr("xl/worksheets/sheet3.xml", sheet)
        parsed = list(pg.xlsx_rows(buf.getvalue(), 3))
        self.assertEqual(parsed[1][:3], ["2026-01-07", serial("2026-03-18"), "375bps - 400bps"])
        sofr = daily("2026-03-18", [4.10] * 70)                          # above 4.00 % all window long: a hike
        f = pg.fed_options(parsed, sofr)
        self.assertEqual(f["windows"][0], {"start": "2026-03-18", "hike": 80.0, "cut": 5.0, "mean_rate": 4.05})
        self.assertEqual((f["track"]["n"], f["track"]["hikes"], f["track"]["brier_hike"]), (1, 1, 0.04))

    def test_minneapolis_spread_and_track(self):
        lines = ['"The data below ..."', '""',
                 '"market","idt","maturity_target","mu","sd","skew","kurt","p10","p50","p90","lg_change_decr","prDec","lg_change_incr","prInc"']
        lines += [f'"sp6m","01/{d:02d}/2025",6,0,0.1,0,0,-0.1,0.02,0.12,-20,0.05,20,0.04' for d in (6, 13)]
        sp = daily("2024-12-01", [100 + 0.05 * i for i in range(400)])
        s = pg.sp_options("\n".join(lines), sp)["sp6m"]
        self.assertEqual((s["as_of"], s["p_decline"]), ("2025-01-13", 0.05))
        self.assertAlmostEqual(s["p10"], math.exp(-0.1) - 1, places=4)
        self.assertEqual((s["track"]["n"], s["track"]["declines"], s["track"]["inside_80"]), (2, 0, 1.0))

    def test_corridor_self_test(self):
        idx = daily("2020-01-01", [100 * (1.001 if i % 2 else 1) for i in range(300)])
        vix = [(d, 20.0) for d, _ in idx]
        c = pg.corridor_check(idx, vix)
        self.assertEqual(c["horizons"]["1"]["in68"], 1.0)                 # 0.1 % moves sit well inside a 20-VIX band

    def test_expectation_problems(self):
        bad = pg.expectation_problems({"sources": [{"house": "X", "url": "http://x", "published": "2026-13-01",
                                                    "items": [{"asset": "Aktien"}]}]})
        text = " | ".join(bad)
        for word in ("edition fehlt", "https://", "kein Datum", "horizon_years", "Zahl"):
            self.assertIn(word, text)
        ok = {"sources": [{"house": "V", "edition": "E", "published": "2026-09", "url": "https://v", "horizon_years": "10",
                           "items": [{"asset": "Aktien", "low": 4.8, "high": 6.8}]}]}
        self.assertEqual(pg.expectation_problems(ok), [])

    def test_rows_and_lines_from_a_snapshot(self):
        snap = {"date": "2026-12-04", "previous": {"gdpnow": 2.5}, "previous_date": "2026-11-27",
                "gdpnow": {"value": 3.1, "unit": "% p. a.", "as_of": "Q4 2026",
                           "track": {"kind": "mae", "n": 2, "mae": 1.0, "unit": "Pp", "since": "Q1 2025", "cases": []}},
                "missing": ["inflation: keine Daten"]}
        r = pg.rows(snap)[0]
        self.assertEqual((r["key"], r["change"]), ("gdpnow", 0.6))
        text = "\n".join(pg.lines(snap))
        self.assertIn("3,10 % auf das Jahr hochgerechnet (Vorwoche 2,50", text)
        self.assertIn("Nicht abrufbar: inflation", text)
        pg.save(snap)
        self.assertEqual(pg.export("2026-12-04")["forecasts"][0]["key"], "gdpnow")


class VisualTest(TempRoot):
    def test_judge_zones(self):
        self.assertEqual(pg.judge("gdpnow", 3.1)["zone"], "grün")
        self.assertEqual(pg.judge("gdpnow", -0.5)["zone"], "rot")
        self.assertEqual(pg.judge("recession_12m", 45)["zone"], "rot")
        self.assertEqual(pg.judge("inflation", -0.06)["words"], "Inflation im üblichen Rahmen")
        self.assertIsNone(pg.judge("unknown", 1))

    def test_corridor_factor_and_options_band(self):
        idx = daily("2020-01-01", [100 * (1.001 if i % 2 else 1) for i in range(300)])
        c = pg.corridor_check(idx, [(d, 20.0) for d, _ in idx])
        self.assertLess(c["horizons"]["1"]["k68"], 1)                   # realised moves were much smaller
        snap = {"sp_options": {"sp6m": {"as_of": "2026-11-18", "p10": -0.15, "p50": 0.05, "p90": 0.18}}}
        b = pg.options_band(snap, "2026-12-04", 100.0, ["2026-12-04", "2027-06-04"])
        self.assertEqual(b["band"][0], {"date": "2026-12-04", "lo80": 100.0, "hi80": 100.0, "mid": 100.0})
        self.assertAlmostEqual(b["band"][1]["lo80"], 85.0, delta=0.3)     # after about six months: the full range

    def test_headlines_for_the_ticker(self):
        from depot.export import _headlines
        h = _headlines([{"text": "Fed erhöht", "source": "Fed", "url": "javascript:alert(1)", "time": "20:00"},
                        {"text": " "}, "kaputt", {"text": "x" * 300, "source": "dpa-AFX", "url": "https://a.de"}])
        self.assertEqual(len(h), 2)
        self.assertEqual(h[0]["url"], "")
        self.assertEqual(len(h[1]["text"]), 160)
