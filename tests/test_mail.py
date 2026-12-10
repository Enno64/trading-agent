import importlib.util
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("send_report", ROOT / ".github" / "scripts" / "send_report.py")
send_report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(send_report)


class MailTest(unittest.TestCase):
    def test_logo_is_embedded_and_sender_is_metis(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "2026-12-02.html"
            html.write_text('<html><head><title>Metis · Tagesupdate Mi 02.12.2026</title></head>'
                            '<body><img src="cid:metis-logo"></body></html>', encoding="utf-8")
            html.with_suffix(".md").write_text("# Metis", encoding="utf-8")
            msg = send_report.build(str(html), "agent@example.com", "me@example.com")
        self.assertEqual(msg["Subject"], "Metis · Tagesupdate Mi 02.12.2026")
        self.assertEqual(msg["From"], "Metis <agent@example.com>")
        images = [p for p in msg.walk() if p.get_content_type() == "image/png"]
        self.assertEqual(len(images), 1)
        self.assertEqual(images[0]["Content-ID"], "<metis-logo>")

    def test_mnemosyne_mail_has_its_own_sender_and_logo(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "2026-12-04-mnemosyne.html"
            html.write_text('<html><head><title>Mnemosyne · Wochenrückblick KW 49 (30.11.–04.12.2026)</title></head>'
                            '<body><img src="cid:mnemosyne-logo"></body></html>', encoding="utf-8")
            msg = send_report.build(str(html), "agent@example.com", "me@example.com")
        self.assertEqual(msg["From"], "Mnemosyne <agent@example.com>")
        images = [p for p in msg.walk() if p.get_content_type() == "image/png"]
        self.assertEqual([i["Content-ID"] for i in images], ["<mnemosyne-logo>"])
        self.assertEqual(images[0].get_content(), (ROOT / "assets" / "mnemosyne-96.png").read_bytes())

    def test_missing_logo_falls_back_to_metis(self):
        original = dict(send_report.LOGOS)
        send_report.LOGOS["mnemosyne-logo"] = "gibt-es-nicht.png"
        try:
            self.assertEqual(send_report._logo("mnemosyne-logo").name, "metis-96.png")
        finally:
            send_report.LOGOS.clear()
            send_report.LOGOS.update(original)

    def test_hyperion_logo_never_falls_back_to_metis(self):
        original = dict(send_report.LOGOS)
        send_report.LOGOS["hyperion-logo"] = "gibt-es-nicht.png"
        try:
            self.assertIsNone(send_report._logo("hyperion-logo"))
        finally:
            send_report.LOGOS.clear()
            send_report.LOGOS.update(original)

    def test_sender_never_comes_from_elsewhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "x.html"
            html.write_text("<html><head><title>Bank &amp; Co · Hinweis</title></head><body></body></html>",
                            encoding="utf-8")
            msg = send_report.build(str(html), "agent@example.com", "me@example.com")
        self.assertEqual(msg["From"], "Metis <agent@example.com>")


class AudioMailTest(unittest.TestCase):
    def test_briefing_is_attached_and_a_missing_file_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "2026-12-10.html"
            html.write_text("<html><head><title>Metis · Tagesupdate</title></head><body></body></html>", encoding="utf-8")
            mp3 = Path(tmp) / "a.mp3"
            mp3.write_bytes(b"ID3mp3")
            sent = []
            with unittest.mock.patch.dict(send_report.os.environ, {"MAIL_USERNAME": "agent@example.com",
                                                                   "MAIL_PASSWORD": "x", "MAIL_TO": "me@example.com"}), \
                    unittest.mock.patch.object(send_report, "deliver", lambda msg, u, p: sent.append(msg)):
                send_report.main([str(html), "--audio", str(mp3)])
                send_report.main([str(html), "--audio", str(Path(tmp) / "fehlt.mp3")])
                send_report.main(["--probe", str(mp3), "--label", "google · Charon"])
        files = [[(p.get_content_type(), p.get_filename()) for p in m.walk() if p.get_filename()] for m in sent]
        self.assertEqual(files[0], [("audio/mpeg", "Metis-Briefing-2026-12-10.mp3")])
        self.assertEqual(files[1], [])
        self.assertEqual(sent[2]["Subject"], "Metis · Hörprobe google · Charon")
        self.assertEqual(files[2], [("audio/mpeg", "Metis-Hoerprobe.mp3")])
