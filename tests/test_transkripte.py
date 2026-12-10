import json

from depot import guard, transkripte
from tests.support import TempRoot

FEEDS = {"feeds": [{"id": "yt", "name": "Kanal", "kind": "youtube", "url": "https://y.example", "role": "Asien"},
                   {"id": "pod", "name": "Podcast", "kind": "podcast", "url": "https://p.example", "role": "Council"}]}


def item(feed, vid, day, short=False, source="Kanal", role="Asien"):
    return {"id": f"{feed}:{vid}", "title": f"Video {vid}", "date": day, "link": f"https://www.youtube.com/watch?v={vid}",
            "summary": "Worum es geht.", "short": short, "feed": feed, "source": source, "role": role, "first_seen": day}


class TranskripteTest(TempRoot):
    def setUp(self):
        super().setUp()
        (self.root / "research").mkdir(exist_ok=True)
        (self.root / "data").mkdir(exist_ok=True)
        (self.root / "research" / "medien.json").write_text(json.dumps(FEEDS), encoding="utf-8")
        self.items([item("yt", "aaaaaaaaaaa", "2026-12-08"), item("yt", "sssssssssss", "2026-12-09", short=True),
                    item("yt", "ooooooooooo", "2026-11-20"), item("pod", "guid-1234567", "2026-12-09", source="Podcast")])
        self.box = self.root / "research" / "transkripte" / "eingang"

    def items(self, items):
        (self.root / "data" / "medien.json").write_text(json.dumps({"items": items}), encoding="utf-8")

    def drop(self, name, text="Hallo"):
        self.box.mkdir(parents=True, exist_ok=True)
        (self.box / name).write_text(text, encoding="utf-8")

    def test_new_youtube_videos_enter_the_list_once(self):
        added = transkripte.update("2026-12-10")
        self.assertEqual([v["id"] for v in added], ["aaaaaaaaaaa"])         # no short, no podcast, nothing too old
        v = transkripte.load()["videos"][0]
        self.assertEqual((v["kanal"], v["rolle"], v["status"], v["aufgenommen"]), ("Kanal", "Asien", "offen", "2026-12-10"))
        self.assertEqual(v["url"], "https://www.youtube.com/watch?v=aaaaaaaaaaa")
        self.assertEqual(transkripte.update("2026-12-11"), [])
        self.assertEqual(len(transkripte.load()["videos"]), 1)
        self.assertEqual([v["id"] for v in transkripte.open_entries()], ["aaaaaaaaaaa"])

    def test_transcript_is_read_then_marked_and_archived(self):
        transkripte.update("2026-12-10")
        self.drop("aaaaaaaaaaa.txt", "WEBVTT\n\n1\n00:00.000 --> 00:02.000\nZinsen in\n\n2\n00:02.000 --> 00:04.000\nHongkong.\n")
        self.assertEqual([v["id"] for v, _ in transkripte.ready()], ["aaaaaaaaaaa"])
        self.assertEqual(transkripte.open_entries(), [])
        self.assertEqual(transkripte.text("aaaaaaaaaaa"), "Zinsen in Hongkong.")
        self.assertEqual(transkripte.done("2026-12-11", ["aaaaaaaaaaa", "unbekannt123"]),
                         ["unbekannt123: nicht in research/transkripte/liste.json"])
        self.assertTrue((self.box / "aaaaaaaaaaa.txt").exists())              # all or nothing
        self.assertEqual(transkripte.done("2026-12-11", ["aaaaaaaaaaa"]), [])
        self.assertFalse((self.box / "aaaaaaaaaaa.txt").exists())
        kept = self.root / "research" / "transkripte" / "archiv" / "2026-12-08_aaaaaaaaaaa.txt"
        self.assertTrue(kept.exists())                                          # moved unchanged, named by video date
        self.assertIn("00:00.000 --> 00:02.000", kept.read_text(encoding="utf-8"))
        v = transkripte.load()["videos"][0]
        self.assertEqual((v["status"], v["erledigt"], v["archiv"]),
                         ("verarbeitet", "2026-12-11", "research/transkripte/archiv/2026-12-08_aaaaaaaaaaa.txt"))
        self.assertEqual(transkripte.text("aaaaaaaaaaa"), "Zinsen in Hongkong.")   # still readable for the review
        self.assertEqual(len(transkripte.lines_archive()), 1)
        self.drop("aaaaaaaaaaa.txt")                                            # dropped again: not read twice
        self.assertEqual(transkripte.ready(), [])
        self.assertEqual(transkripte.strays(), ["aaaaaaaaaaa.txt"])

    def test_missing_marker_unknown_files_and_expiry(self):
        transkripte.update("2026-12-10")
        self.drop("aaaaaaaaaaa.fehlt", "Keine Untertitel\nzweite Zeile")
        self.drop("fremd123456.txt")
        self.drop("notiz.md")
        self.drop(".gitkeep", "")
        self.assertEqual(sorted(transkripte.strays()), ["fremd123456.txt", "notiz.md"])
        transkripte.update("2026-12-11")
        v = transkripte.load()["videos"][0]
        self.assertEqual((v["status"], v["grund"]), ("kein Transkript", "Keine Untertitel"))
        self.assertFalse((self.box / "aaaaaaaaaaa.fehlt").exists())
        self.items([item("yt", "bbbbbbbbbbb", "2026-12-11")])
        transkripte.update("2026-12-12")
        transkripte.update("2026-12-27")                                        # 15 days later
        b = next(v for v in transkripte.load()["videos"] if v["id"] == "bbbbbbbbbbb")
        self.assertEqual(b["status"], "abgelaufen")
        self.drop("bbbbbbbbbbb.txt")                                            # late transcript is still read
        self.assertEqual([v["id"] for v, _ in transkripte.ready()], ["bbbbbbbbbbb"])
        transkripte.update("2027-05-01")                    # closed entries leave after 120 days, unless a transcript waits
        self.assertEqual([v["id"] for v in transkripte.load()["videos"]], ["bbbbbbbbbbb"])

    def test_archive_keeps_a_year_then_deletes(self):
        transkripte.update("2026-12-10")
        self.drop("aaaaaaaaaaa.txt")
        transkripte.done("2026-12-11", ["aaaaaaaaaaa"])
        (self.root / "research" / "transkripte" / "archiv" / "notiz.md").write_text("bleibt", encoding="utf-8")
        transkripte.update("2027-06-01")                   # past 120 days: the entry stays while its file is archived
        self.assertEqual([v["id"] for v in transkripte.load()["videos"]], ["aaaaaaaaaaa"])
        transkripte.update("2027-12-08")                   # exactly a year after the video: still there
        self.assertIn("aaaaaaaaaaa", transkripte.archived())
        transkripte.update("2027-12-09")
        self.assertEqual(transkripte.archived(), {})
        self.assertEqual(transkripte.load()["videos"], [])
        self.assertTrue((self.root / "research" / "transkripte" / "archiv" / "notiz.md").exists())

    def test_user_requests_older_videos(self):
        transkripte.update("2026-12-10")
        self.assertEqual(transkripte.video_id("https://www.youtube.com/watch?v=ooooooooooo&t=10"), "ooooooooooo")
        self.assertEqual(transkripte.video_id("https://youtu.be/ooooooooooo"), "ooooooooooo")
        ids, bad = transkripte.request("2026-12-10", ["ooooooooooo", "unbekannt123"])
        self.assertEqual((ids, len(bad)), ([], 1))                       # all or nothing
        ids, bad = transkripte.request("2026-12-10", ["https://www.youtube.com/watch?v=ooooooooooo"])
        self.assertEqual((ids, bad), (["ooooooooooo"], []))
        v = next(v for v in transkripte.load()["videos"] if v["id"] == "ooooooooooo")
        self.assertEqual((v["status"], v["angefordert"], v["datum"]), ("offen", "2026-12-10", "2026-11-20"))
        self.drop("ooooooooooo.txt")
        transkripte.done("2026-12-11", ["ooooooooooo"])
        self.assertEqual(transkripte.request("2026-12-11", ["ooooooooooo"])[1],
                         ["ooooooooooo: Transkript schon gelesen (im Archiv)"])

    def test_transcript_read_from_a_mail(self):
        ids, bad = transkripte.mark_mail("2026-12-09", ["https://www.youtube.com/watch?v=aaaaaaaaaaa"])
        self.assertEqual((ids, bad), (["aaaaaaaaaaa"], []))
        v = transkripte.load()["videos"][0]
        self.assertEqual((v["status"], v["per_mail"], v.get("archiv")), ("verarbeitet", "2026-12-09", None))
        self.assertEqual(transkripte.mark_mail("2026-12-09", ["fremd123456"])[1][0][:11], "fremd123456")
        from depot import medien
        item = medien.export()["feeds"][0]["items"]
        self.assertEqual(next(x for x in item if x["id"] == "aaaaaaaaaaa")["transcript"], "mail")

    def test_podcast_items_go_when_the_feed_moves_to_youtube(self):
        from depot import medien
        store = json.loads((self.root / "data" / "medien.json").read_text(encoding="utf-8"))
        store["items"].append(item("yt", "7c40c2b4-f344-11f1-81c7-5f29f7c7c4ca", "2026-12-08"))
        (self.root / "data" / "medien.json").write_text(json.dumps(store), encoding="utf-8")
        medien.update("2026-12-10", fetch=lambda u: (_ for _ in ()).throw(OSError()))
        ids = [x["id"] for x in medien.load()["items"]]
        self.assertNotIn("yt:7c40c2b4-f344-11f1-81c7-5f29f7c7c4ca", ids)    # not a YouTube id: old podcast entry
        self.assertIn("yt:aaaaaaaaaaa", ids)
        self.assertIn("pod:guid-1234567", ids)                            # real podcast feeds keep their entries

    def test_long_transcripts_come_in_parts(self):
        transkripte.update("2026-12-10")
        self.drop("aaaaaaaaaaa.txt", " ".join(["Wort"] * 15000))
        parts = transkripte.parts("aaaaaaaaaaa")
        self.assertGreater(len(parts), 2)
        self.assertTrue(all(len(p) <= transkripte.PART for p in parts))
        self.assertTrue(all(len(ln) <= 110 for ln in parts[0].splitlines()))
        self.assertEqual(sum(p.count("Wort") for p in parts), 15000)
        with self.assertRaises(ValueError):
            transkripte.text("fehlt123456")

    def test_guard_allows_the_hand_over_but_not_the_readme(self):
        self.assertEqual(guard.forbidden(["research/transkripte/liste.json", "research/transkripte/eingang/aaaaaaaaaaa.txt",
                                          "research/transkripte/archiv/2026-12-08_aaaaaaaaaaa.txt",
                                          "research/transkripte/README.md"]), ["research/transkripte/README.md"])
