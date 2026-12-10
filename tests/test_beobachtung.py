import json

from depot import beobachtung as bo
from tests.support import TempRoot as _Root


class TempRoot(_Root):
    def write_text(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def write(self, rel, obj):
        self.write_text(rel, json.dumps(obj, ensure_ascii=False))


def chart(isin, points, ref=None):
    doc = {"isin": isin, "timeframe": "one_year", "currency": "EUR",
           "dataPoints": [{"midPrice": v, "timestampUtc": t} for t, v in points]}
    if ref:
        doc["closingReferencePoint"] = {"midPrice": ref[1], "timestampUtc": ref[0]}
    return doc


class QuotesTest(TempRoot):
    def test_problems_reject_extra_fields_and_foreign_isins(self):
        doc = {"date": "2026-12-04", "prices": {
            "IE00B4ND3602": {"close": 66.4, "time": "2026-12-04T21:20:00Z"},
            "GB00BLD4ZL17": {"close": 46.2, "performances": [{"timeframe": "SINCE_BUY"}]},
            "DE0000000000": {"close": 1.0},
            "IE00B4L5YX21": {"close": -1},
            "IE00BJ5JPG56": {"close": 4.4, "time": "2026-12-03T21:20:00Z"}}}
        text = " | ".join(bo.problems(doc, "2026-12-04"))
        self.assertIn("GB00BLD4ZL17: nur close und time erlaubt", text)    # nothing account-related slips through
        self.assertIn("DE0000000000: nicht in der Beobachtungsliste", text)
        self.assertIn("IE00B4L5YX21: close muss eine positive Zahl sein", text)
        self.assertIn("IE00BJ5JPG56: Kurs ist nicht von 2026-12-04", text)
        self.assertNotIn("IE00B4ND3602", text)

    def test_history_uses_berlin_days_and_daily_files_win(self):
        self.write("data/beobachtung/verlauf/IE00B4ND3602.json", chart("IE00B4ND3602", [
            ("2026-12-01T22:30:00Z", 10.0),          # 23:30 in Berlin, still the 1st
            ("2026-12-02T23:30:00Z", 11.0),          # 00:30 in Berlin on the 3rd
            ("2026-12-04T14:00:00Z", 99.0)],         # intraday point of the day itself: not a close
            ref=("2026-11-30T21:00:00Z", 9.0)))
        self.write("data/beobachtung/kurse/2026-12-03.json",
                   {"date": "2026-12-03", "prices": {"IE00B4ND3602": {"close": 12.0}}})
        s = bo.history("IE00B4ND3602", "2026-12-04")
        self.assertEqual(s, [("2026-11-30", 9.0), ("2026-12-01", 10.0), ("2026-12-03", 12.0)])
        self.assertEqual(bo.history("IE00B4ND3602", "2026-12-01")[-1], ("2026-12-01", 10.0))   # its own close counts

    def test_changes_with_gaps(self):
        s = [("2025-12-31", 100.0), ("2026-11-20", 80.0), ("2026-11-27", 90.0), ("2026-12-02", 99.0)]
        c = bo.changes(s, "2026-12-04")
        self.assertEqual(c["w1"], {"value": 0.1, "since": "2026-11-27"})
        self.assertEqual(c["ytd"], {"value": -0.01, "since": "2025-12-31"})
        self.assertIsNone(c["y1"])                                          # nothing a year back
        r = bo.year_range(s, "2026-12-04")
        self.assertEqual((r["high"], r["low"], r["from_high"]), (100.0, 80.0, -0.01))

    def test_correlation_needs_enough_pairs(self):
        days = [f"2026-{m:02d}-{d:02d}" for m in (10, 11) for d in range(1, 29, 2)]
        a = [(d, 100 + i % 3) for i, d in enumerate(days)]
        b = [(d, 200 + 2 * (i % 3)) for i, d in enumerate(days)]
        c = bo.correlation(a, b, "2026-11-30")
        self.assertEqual(c["value"], 1.0)
        self.assertEqual(bo.corr_words(c["value"]), "läuft stark mit Aktien")
        self.assertIsNone(bo.correlation(a[:5], b[:5], "2026-11-30")["value"])


class MarketsTest(TempRoot):
    def test_only_price_markets_on_bitcoin_and_gold(self):
        self.assertEqual(bo.asset_of("Will Bitcoin dip to $45,000 by December 31, 2026?"), "bitcoin")
        self.assertEqual(bo.asset_of("Will Gold (GC) hit (HIGH) $5,000 by end of December?"), "gold")
        self.assertIsNone(bo.asset_of("Will the Golden State Warriors win above 50 games?"))
        self.assertIsNone(bo.asset_of("Will Germany win a gold medal in biathlon?"))
        self.assertIsNone(bo.asset_of("Will MicroStrategy buy more bitcoin?"))           # no price question

    def test_pick_prefers_open_markets(self):
        def m(i, q, p, vol, end="2026-12-31"):
            return {"id": i, "question": q, "outcomes": '["Yes", "No"]', "outcomePrices": json.dumps([str(p), str(1 - p)]),
                    "volumeNum": vol, "endDate": end, "events": [{"slug": f"s{i}"}]}
        raw = [m(1, "Will Bitcoin reach $250,000 by December 31?", 0.002, 9e6),
               m(2, "Will Bitcoin dip to $45,000 by December 31?", 0.4, 5e6),
               m(3, "Will Bitcoin dip to $50,000 by December 31?", 0.77, 4e6),
               m(4, "Will Bitcoin hit $60,000 in 2028?", 0.5, 8e6, end="2028-12-31"),     # too far away
               m(5, "Will Gold close above $4,000?", 0.6, 50_000)]                         # too little volume
        picked = bo.pick_markets(raw, "2026-12-04")
        self.assertEqual([x["id"] for x in picked["bitcoin"]], ["2", "3", "1"])
        self.assertEqual(picked["gold"], [])


class AsiaTest(TempRoot):
    def test_dates_from_the_asia_table_only(self):
        self.write_text("research/termine.md", "# Makro\n\n| Datum | Ereignis | Quelle | Status |\n|---|---|---|---|\n"
                        "| 10.12.2026 | US-CPI | https://bls.gov | bestätigt |\n\n## Asien-Termine\n\n"
                        "| Datum | Ereignis | Quelle | Status |\n|---|---|---|---|\n"
                        "| 18.–19.12.2026 | Bank of Japan, Zinsentscheid | https://www.boj.or.jp | bestätigt |\n"
                        "| 10.01.2027 | TSMC Monatsumsatz Dezember | https://investor.tsmc.com | unbestätigt (Suche) |\n"
                        "| 01.12.2026 | China-PMI | https://stats.gov.cn | bestätigt |\n")
        d = bo.asia_dates("2026-12-04")
        self.assertEqual([(x["date"], x["status"]) for x in d], [("2026-12-19", "bestätigt"), ("2027-01-10", "unbestätigt")])

    def test_news_with_region(self):
        self.write("data/news/2026-12-04.json", {"date": "2026-12-04", "updated": "12:46", "items": [
            {"time": "11:00", "text": "Nikkei schließt deutlich tiefer.", "source": "Nikkei Asia", "region": "Asien",
             "url": "https://asia.nikkei.com/x"},
            {"time": "10:00", "text": "Dax leicht im Minus.", "source": "dpa-AFX"}]})
        n = bo.asia_news({"date": "2026-12-04", "headlines": [
            {"text": "TSMC meldet Rekordumsatz im November.", "source": "TSMC", "region": "Asien", "time": "08:00",
             "url": "javascript:x"}]})
        self.assertEqual([x["text"] for x in n], ["Nikkei schließt deutlich tiefer.", "TSMC meldet Rekordumsatz im November."])
        self.assertEqual(n[1]["url"], "")

    def test_build_and_export_shape(self):
        self.write("data/beobachtung/verlauf/IE00B4L5YX21.json", chart("IE00B4L5YX21", [
            ("2026-12-01T21:00:00Z", 70.0), ("2026-12-02T21:00:00Z", 71.0), ("2026-12-03T21:00:00Z", 72.0)]))
        self.write("data/beobachtung/kurse/2026-12-04.json",
                   {"date": "2026-12-04", "prices": {"IE00B4L5YX21": {"close": 73.0}}})
        b = bo.build("2026-12-04")
        japan = b["asia"]["markets"][0]
        self.assertEqual((japan["name"], japan["last"], japan["changes"]["d1"]), ("Japan", 73.0, round(73 / 72 - 1, 4)))
        self.assertIn("Gold: keine Kurse", b["missing"])
        self.assertTrue(any("Japan (iShares Core MSCI Japan IMI (Acc)): 73 €" in x for x in bo.lines(b)))


class RealPriceTest(TempRoot):
    def test_real_price_sources_in_order(self):
        self.write_text("data/beobachtung/fred/CBBTCUSD.csv", "date,value\n2026-12-01,60000\n2026-12-02,59000\n2026-12-03,53000\n")
        self.write("data/beobachtung/verlauf/BTCUSD.json", {"symbol": "BTCUSD", "rows": [["2026-12-03", 52786.49]]})
        self.write("data/beobachtung/kurse/2026-12-04.json", {"date": "2026-12-04", "prices": {
            "BTCUSD": {"close": 44663.25, "time": 1796421601}}})
        s = bo.history_real("BTCUSD", "2026-12-04")
        self.assertEqual(s, [("2026-12-01", 60000.0), ("2026-12-02", 59000.0), ("2026-12-03", 52786.49),
                             ("2026-12-04", 44663.25)])

    def test_quotes_from_fmp_with_unix_time(self):
        doc = {"date": "2026-12-04", "prices": {"GCUSD": {"close": 3783.3, "time": 1796421601},
                                                "BTCUSD": {"close": 44663.25, "time": 1796465183}}}
        text = " | ".join(bo.problems(doc, "2026-12-04"))
        self.assertNotIn("GCUSD", text)                                    # 21:20 UTC on the 4th
        self.assertIn("BTCUSD: Kurs ist nicht von 2026-12-04", text)       # taken the next morning

    def test_card_leads_with_the_real_price(self):
        self.write("data/beobachtung/verlauf/GCUSD.json", {"symbol": "GCUSD", "rows": [["2026-12-03", 3770.9], ["2026-12-04", 3783.3]]})
        self.write("data/beobachtung/verlauf/IE00B4ND3602.json", chart("IE00B4ND3602", [
            ("2026-12-03T21:00:00Z", 67.0), ("2026-12-04T21:00:00Z", 67.96)]))
        gold = bo.build("2026-12-04")["assets"][0]
        self.assertEqual((gold["last"], gold["currency"], gold["unit"]), (3783.3, "USD", "$ je Unze"))
        self.assertEqual((gold["etp"]["last"], gold["etp"]["currency"]), (67.96, "EUR"))


def unix(y, m, d, hh, mm):
    from datetime import datetime, timezone
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


class CurrentPriceTest(TempRoot):
    """Gold and bitcoin between the daily runs: data/beobachtung/aktuell/TAG.json from the news runs."""

    def gold_closes(self):
        self.write("data/beobachtung/verlauf/GCUSD.json", {"symbol": "GCUSD", "rows": [["2026-12-03", 3770.9], ["2026-12-04", 3783.3]]})
        self.write("data/beobachtung/verlauf/IE00B4ND3602.json", chart("IE00B4ND3602", [
            ("2026-12-03T21:00:00Z", 67.0), ("2026-12-04T21:00:00Z", 67.96)]))

    def test_only_fmp_price_and_time_from_the_day(self):
        doc = {"date": "2026-12-07", "prices": {
            "GCUSD": {"price": 3801.2, "time": unix(2026, 12, 7, 11, 2)},
            "BTCUSD": {"price": 46000.0, "time": unix(2026, 12, 6, 22, 0)},        # 23:00 Berlin on the 6th
            "IE00B4ND3602": {"price": 68.1, "time": unix(2026, 12, 7, 11, 2)}}}
        text = " | ".join(bo.problems_now(doc, "2026-12-07"))
        self.assertNotIn("GCUSD:", text)
        self.assertIn("BTCUSD: Kurs ist nicht von 2026-12-07", text)
        self.assertIn("IE00B4ND3602: erlaubt sind nur", text)
        extra = {"date": "2026-12-07", "prices": {"GCUSD": {"price": 3801.2, "time": unix(2026, 12, 7, 11, 2), "change": 1}}}
        self.assertIn("genau price und time", " ".join(bo.problems_now(extra, "2026-12-07")))

    def test_card_shows_the_current_price_after_the_last_close(self):
        self.gold_closes()
        self.write("data/beobachtung/aktuell/2026-12-07.json", {"date": "2026-12-07", "prices": {
            "GCUSD": {"price": 3821.2, "time": unix(2026, 12, 7, 11, 2)}}})
        gold = bo.build("2026-12-04")["assets"][0]
        now = gold["now"]
        self.assertEqual((now["price"], now["date"], now["time"], now["close_date"]), (3821.2, "2026-12-07", "12:02", "2026-12-04"))
        self.assertAlmostEqual(now["since_close"], 3821.2 / 3783.3 - 1)
        self.assertEqual(gold["last"], 3783.3)                              # the close stays the close
        self.assertIn("seit Schluss am 2026-12-04", bo.now_lines("2026-12-07")[0])

    def test_no_current_price_once_the_day_is_closed(self):
        self.gold_closes()
        self.write("data/beobachtung/aktuell/2026-12-07.json", {"date": "2026-12-07", "prices": {
            "GCUSD": {"price": 3821.2, "time": unix(2026, 12, 7, 11, 2)}}})
        self.write("data/beobachtung/kurse/2026-12-07.json", {"date": "2026-12-07", "prices": {
            "GCUSD": {"close": 3830.0, "time": unix(2026, 12, 7, 21, 20)}}})
        gold = bo.build("2026-12-07")["assets"][0]
        self.assertNotIn("now", gold)
        self.assertEqual((gold["last"], gold["last_date"]), (3830.0, "2026-12-07"))

    def test_news_export_writes_no_watchlist(self):
        from depot import export
        out = self.root / "out"
        paths = export.write(out, {"news": [], "beobachtung": {"assets": []}})
        self.assertEqual(sorted(p.name for p in paths), ["beobachtung.json", "news.json"])
