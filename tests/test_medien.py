import json

from depot import medien
from tests.support import TempRoot

YT = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"
 xmlns:media="http://search.yahoo.com/mrss/"><title>Kanal</title>
<entry><yt:videoId>abcdefghijk</yt:videoId><title>Hongkong 2027</title><link rel="alternate" href="https://www.youtube.com/watch?v=abcdefghijk"/>
<published>2026-12-08T10:00:00+00:00</published><media:group><media:description>Abonniere jetzt: https://x.example
Worum es geht: Zinsen in Hongkong.
0:00 Intro
1:02:03 Schluss
#finanzen</media:description></media:group></entry>
<entry><yt:videoId>s1s1s1s1s1s</yt:videoId><title>Kurz #shorts</title><link rel="alternate" href="https://www.youtube.com/shorts/s1s1s1s1s1s"/>
<published>2026-12-09T10:00:00+00:00</published></entry></feed>"""

POD = b"""<?xml version="1.0"?><rss xmlns:podcast="https://podcastindex.org/namespace/1.0"><channel><title>P</title>
<item><title>Folge 2</title><guid>g2</guid><pubDate>Wed, 09 Dec 2026 05:00:00 GMT</pubDate><description>&lt;p&gt;Nvidia und Zinsen&lt;/p&gt;</description>
<podcast:transcript url="https://p.example/2.vtt" type="text/vtt"/></item>
<item><title>Folge 1</title><guid>g1</guid><pubDate>Mon, 07 Dec 2026 05:00:00 GMT</pubDate><description>Alt</description></item>
</channel></rss>"""

FEEDS = {"feeds": [{"id": "yt", "name": "Kanal", "kind": "youtube", "url": "https://y.example", "role": "Asien"},
                   {"id": "pod", "name": "Podcast", "kind": "podcast", "url": "https://p.example", "role": "Council"}]}


class MedienTest(TempRoot):
    def setUp(self):
        super().setUp()
        (self.root / "research").mkdir(exist_ok=True)
        (self.root / "research" / "medien.json").write_text(json.dumps(FEEDS), encoding="utf-8")
        self.pages = {"https://y.example": YT, "https://p.example": POD,
                      "https://p.example/2.vtt": b"WEBVTT\n\n1\n00:00.000 --> 00:02.000\nHallo und\n\n2\n00:02.000 --> 00:04.000\nwillkommen.\n"}

    def test_feeds_are_read_without_ads_and_shorts(self):
        new, errors = medien.update("2026-12-09", fetch=self.pages.__getitem__)
        self.assertEqual(errors, [])
        self.assertEqual([x["title"] for x in new], ["Folge 2"])            # first run: only today's, no short
        yt = medien.latest("yt")
        self.assertEqual([x["title"] for x in yt], ["Hongkong 2027"])
        self.assertEqual(yt[0]["summary"], "Worum es geht: Zinsen in Hongkong.")
        self.assertEqual(medien.load()["items"][0]["first_seen"], "2026-12-09")
        self.assertEqual(medien.transcript("pod:g2", fetch=self.pages.__getitem__), "Hallo und willkommen.")
        with self.assertRaises(ValueError):
            medien.transcript("pod:g1", fetch=self.pages.__getitem__)       # no transcript in the feed

    def test_later_runs_report_new_items_and_errors(self):
        medien.update("2026-12-09", fetch=self.pages.__getitem__)
        self.pages["https://p.example"] = POD.replace(b"<item><title>Folge 2", b"<item><title>Folge 3</title><guid>g3</guid>"
                                                      b"<pubDate>Thu, 10 Dec 2026 05:00:00 GMT</pubDate></item><item><title>Folge 2")
        del self.pages["https://y.example"]
        new, errors = medien.update("2026-12-10", fetch=lambda u: self.pages[u] if u in self.pages else (_ for _ in ()).throw(OSError()))
        self.assertEqual([x["title"] for x in new], ["Folge 3"])
        self.assertEqual(errors, ["Kanal: Feed nicht lesbar (OSError)"])
        self.assertEqual(medien.lines(medien.since("2026-12-10")), ["Podcast: Folge 3 (10.12.)"])

    def test_catalog_problems(self):
        bad = medien.problems([{"id": "a", "kind": "tiktok", "role": "x", "url": "http://a"}, {"id": "a"}])
        self.assertTrue(any("kind" in b for b in bad) and any("doppelt" in b for b in bad) and any("https" in b for b in bad))


class LongFormTest(TempRoot):
    def setUp(self):
        super().setUp()
        (self.root / "research").mkdir(exist_ok=True)
        self.feed = {"id": "kanal", "name": "Kanal", "kind": "youtube", "role": "Asien",
                     "url": "https://www.youtube.com/feeds/videos.xml?channel_id=UC39jphb_m0Cv6MHHWGyP8iQ"}
        (self.root / "research" / "medien.json").write_text(json.dumps({"feeds": [self.feed]}), encoding="utf-8")

    def test_regular_videos_feed_and_back_catalogue(self):
        long_url = medien.long_form_url(self.feed)
        self.assertEqual(long_url, "https://www.youtube.com/feeds/videos.xml?playlist_id=UULF39jphb_m0Cv6MHHWGyP8iQ")
        self.assertEqual(medien.channel_url(self.feed), "https://www.youtube.com/channel/UC39jphb_m0Cv6MHHWGyP8iQ")
        pages = {self.feed["url"]: YT}                                   # long-form feed fails: channel feed is used
        new, errors = medien.update("2026-12-09", fetch=lambda u: pages[u] if u in pages else (_ for _ in ()).throw(OSError()))
        self.assertEqual(errors, [])
        older = YT.replace(b"<yt:videoId>abcdefghijk</yt:videoId><title>Hongkong 2027</title>",
                           b"<yt:videoId>oldoldoldol</yt:videoId><title>Alt</title>").replace(b"2026-12-08T10", b"2026-11-20T10")
        new, _ = medien.update("2026-12-10", fetch={long_url: older}.__getitem__)
        self.assertEqual(new, [])                                          # published before the last run: not news
        old = next(x for x in medien.load()["items"] if x["id"] == "kanal:oldoldoldol")
        self.assertTrue(old["backfill"])
        self.assertEqual(medien.since("2026-12-10"), [])
        feeds = medien.export()["feeds"]
        self.assertEqual(feeds[0]["channel"], "https://www.youtube.com/channel/UC39jphb_m0Cv6MHHWGyP8iQ")
        self.assertEqual([x["title"] for x in feeds[0]["items"]], ["Hongkong 2027", "Alt"])
