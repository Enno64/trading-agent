import json

from depot import news
from tests.support import TempRoot


class NewsTest(TempRoot):
    def doc(self, items, day="2026-12-07", updated="13:02"):
        return {"date": day, "updated": updated, "items": items}

    def test_problems(self):
        bad = news.problems(self.doc([{"text": "x" * 130, "source": "", "url": "http://a", "time": "25:00"},
                                      {"text": "siehe https://a.de"}], updated="1300"), "2026-12-07")
        text = " | ".join(bad)
        for word in ("updated", "länger als 120", "source fehlt", "https://", "time", "ohne Links"):
            self.assertIn(word, text)
        ok = self.doc([{"text": "EZB lässt Leitzins unverändert", "source": "EZB", "url": "https://www.ecb.europa.eu/x",
                        "time": "12:45"}])
        self.assertEqual(news.problems(ok, "2026-12-07"), [])

    def test_export_merges_and_sorts(self):
        news.folder().mkdir(parents=True)
        news.path("2026-12-07").write_text(json.dumps(self.doc([
            {"text": "Fed-Protokoll zeigt Sorge über Inflation", "source": "Fed", "time": "12:30"},
            {"text": "Ölpreis steigt kräftig", "source": "dpa-AFX", "time": "16:10", "url": "javascript:x"}],
            updated="17:31")), encoding="utf-8")
        dec = {"date": "2026-12-04", "headlines": [{"text": "Arbeitsmarktbericht stärker als erwartet", "source": "BLS",
                                                   "time": "14:30"},
                                                  {"text": "Ölpreis steigt kräftig", "source": "dpa-AFX"}]}
        out = news.export(dec)
        self.assertEqual(out["updated"], "2026-12-07 17:31")
        self.assertEqual([i["text"][:9] for i in out["items"]], ["Ölpreis s", "Fed-Proto", "Arbeitsma"])
        self.assertEqual(out["items"][0]["url"], "")
        self.assertEqual(out["items"][2]["origin"], "Tageslauf")

    def test_region_asia(self):
        bad = news.problems(self.doc([{"text": "Nikkei fällt", "source": "Nikkei Asia", "region": "Europa"}]), "2026-12-07")
        self.assertIn("region nur Asien", " | ".join(bad))
        ok = self.doc([{"text": "Nikkei fällt", "source": "Nikkei Asia", "region": "Asien"}])
        self.assertEqual(news.problems(ok, "2026-12-07"), [])
        news.folder().mkdir(parents=True)
        news.path("2026-12-07").write_text(json.dumps(ok), encoding="utf-8")
        self.assertEqual(news.export(None)["items"][0]["region"], "Asien")
