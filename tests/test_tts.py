import base64
import importlib.util
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tts", ROOT / ".github" / "scripts" / "tts.py")
tts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tts)


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class ChunkTest(unittest.TestCase):
    def test_pieces_stay_under_the_limit_and_keep_paragraphs(self):
        text = "Erster Absatz.\n\nZweiter Absatz.\n\n" + " ".join(["Ein längerer Satz über Märkte."] * 40)
        pieces = tts.chunks(text, 200)
        self.assertTrue(all(len(p.encode()) <= 200 for p in pieces))
        self.assertEqual(pieces[0], "Erster Absatz.\n\nZweiter Absatz.")
        self.assertEqual(" ".join(" ".join(pieces).split()), " ".join(text.split()))

    def test_one_huge_sentence_is_cut_at_spaces(self):
        pieces = tts.chunks("wort " * 100, 60)
        self.assertTrue(all(0 < len(p.encode()) <= 60 for p in pieces))
        self.assertEqual(" ".join(pieces).split(), ["wort"] * 100)


class RequestTest(unittest.TestCase):
    def test_keys_travel_only_in_headers(self):
        g = tts.request("google", "Hallo", "de-DE-Chirp3-HD-Charon", "GKEY")
        self.assertNotIn("GKEY", g.full_url)
        self.assertEqual(g.get_header("X-goog-api-key"), "GKEY")
        self.assertEqual(json.loads(g.data)["voice"], {"languageCode": "de-DE", "name": "de-DE-Chirp3-HD-Charon"})
        a = tts.request("azure", "A & B\n\nC", "de-DE-ConradNeural", "AKEY", region="westeurope")
        self.assertEqual(a.full_url, "https://westeurope.tts.speech.microsoft.com/cognitiveservices/v1")
        self.assertIn(b"<p>A &amp; B</p><p>C</p>", a.data)
        self.assertEqual(a.get_header("Ocp-apim-subscription-key"), "AKEY")
        e = tts.request("elevenlabs", "Hallo", "abcDEF1234567890", "EKEY")
        self.assertTrue(e.full_url.startswith("https://api.elevenlabs.io/v1/text-to-speech/abcDEF1234567890?"))
        self.assertEqual(e.get_header("Xi-api-key"), "EKEY")
        self.assertEqual(json.loads(e.data)["model_id"], "eleven_multilingual_v2")

    def test_missing_settings_are_named(self):
        with self.assertRaisesRegex(ValueError, "AZURE_SPEECH_REGION"):
            tts.request("azure", "x", "de-DE-ConradNeural", "k", region="west europe/../x")
        with self.assertRaisesRegex(ValueError, "TTS_VOICE"):
            tts.request("elevenlabs", "x", "", "k")
        with self.assertRaisesRegex(ValueError, "Unbekannter Anbieter"):
            tts.request("polly", "x", "v", "k")


class SynthesizeTest(unittest.TestCase):
    def test_google_pieces_are_decoded_and_joined(self):
        calls = []

        def opener(req, timeout):
            calls.append(json.loads(req.data)["input"]["text"])
            return Response(json.dumps({"audioContent": base64.b64encode(f"mp3-{len(calls)}".encode()).decode()}).encode())

        with mock.patch.dict(tts.PROVIDERS["google"], {"limit": 20}):
            out = tts.synthesize("google", "Absatz eins.\n\nAbsatz zwei.", "de-DE-Chirp3-HD-Charon", "k", opener=opener)
        self.assertEqual(calls, ["Absatz eins.", "Absatz zwei."])
        self.assertEqual(out, b"mp3-1mp3-2")

    def test_errors_say_what_happened_without_the_key(self):
        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b"API key not valid"))

        with self.assertRaises(RuntimeError) as e:
            tts.synthesize("google", "Hallo.", "de-DE-Chirp3-HD-Charon", "GEHEIM", opener=opener)
        self.assertIn("HTTP 403", str(e.exception))
        self.assertNotIn("GEHEIM", str(e.exception))

    def test_without_provider_or_key_there_is_no_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = Path(tmp) / "t.txt"
            text.write_text("Hallo.", encoding="utf-8")
            with mock.patch.dict(os.environ, {"TTS_PROVIDER": "", "GOOGLE_TTS_KEY": ""}):
                self.assertEqual(tts.main([str(text), str(Path(tmp) / "a.mp3")]), 1)
                self.assertEqual(tts.main([str(text), str(Path(tmp) / "a.mp3"), "--provider", "google"]), 1)
            self.assertFalse((Path(tmp) / "a.mp3").exists())
