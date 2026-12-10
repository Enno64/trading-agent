"""Reads the audio briefing (reports/TAG-audio.txt) aloud with a cloud voice and writes an MP3.
Run by .github/workflows/bericht.yml (attached to the daily update) and hoerprobe.yml (voice sample), never by the
daily run itself.

    python .github/scripts/tts.py reports/2026-12-10-audio.txt out.mp3 [--provider google] [--voice NAME]

Provider and voice come from the GitHub variables TTS_PROVIDER and TTS_VOICE (or the options), the keys only from
GitHub secrets: GOOGLE_TTS_KEY, AZURE_SPEECH_KEY (with the variable AZURE_SPEECH_REGION) and ELEVENLABS_API_KEY.
Each provider has its own key, so several can be tried side by side. Only the speech text leaves GitHub, never a key
in a URL or a log. Standard library only.
"""
import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from xml.sax.saxutils import escape

PROVIDERS = {
    # key: secret with the key; voice: default (None = must be chosen); limit: bytes of text per request
    "google": {"key": "GOOGLE_TTS_KEY", "voice": "de-DE-Chirp3-HD-Charon", "limit": 4500},
    "azure": {"key": "AZURE_SPEECH_KEY", "voice": "de-DE-ConradNeural", "limit": 4500},
    "elevenlabs": {"key": "ELEVENLABS_API_KEY", "voice": None, "limit": 4500},
}
ELEVEN_MODEL = "eleven_multilingual_v2"
TIMEOUT = 120


def chunks(text: str, limit: int) -> list[str]:
    """The text in pieces of at most limit bytes (UTF-8), cut between paragraphs, else between sentences."""
    out: list[str] = []
    current = ""
    pieces = []
    for para in [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]:
        if len(para.encode()) <= limit:
            pieces.append(para)
            continue
        sentence = ""
        for s in re.split(r"(?<=[.!?:])\s+", para):
            while len(s.encode()) > limit:                     # a single sentence longer than the limit: hard cut
                cut = s.encode()[:limit].decode(errors="ignore").rsplit(" ", 1)[0] or s[:limit // 4]
                pieces.append(cut)
                s = s[len(cut):].strip()
            if sentence and len((sentence + " " + s).encode()) > limit:
                pieces.append(sentence)
                sentence = s
            else:
                sentence = (sentence + " " + s).strip()
        if sentence:
            pieces.append(sentence)
    for piece in pieces:
        joined = current + "\n\n" + piece if current else piece
        if len(joined.encode()) <= limit:
            current = joined
        else:
            out.append(current)
            current = piece
    if current:
        out.append(current)
    return out


def request(provider: str, text: str, voice: str, key: str, region: str = "", model: str = "") -> urllib.request.Request:
    """The HTTP request for one piece of text; the key travels only in a header."""
    if provider == "google":
        lang = "-".join(voice.split("-")[:2])
        body = {"input": {"text": text}, "voice": {"languageCode": lang, "name": voice},
                "audioConfig": {"audioEncoding": "MP3"}}
        return urllib.request.Request("https://texttospeech.googleapis.com/v1/text:synthesize",
                                      data=json.dumps(body).encode(), method="POST",
                                      headers={"Content-Type": "application/json; charset=utf-8",
                                               "X-Goog-Api-Key": key})
    if provider == "azure":
        if not re.fullmatch(r"[a-z0-9]+", region or ""):
            raise ValueError("Variable AZURE_SPEECH_REGION fehlt oder ist ungültig (z. B. westeurope)")
        lang = "-".join(voice.split("-")[:2])
        paras = "".join(f"<p>{escape(p.strip())}</p>" for p in text.split("\n\n") if p.strip())
        ssml = (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='{escape(lang)}'>"
                f"<voice name='{escape(voice)}'>{paras}</voice></speak>")
        return urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
                                      data=ssml.encode(), method="POST",
                                      headers={"Content-Type": "application/ssml+xml",
                                               "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
                                               "Ocp-Apim-Subscription-Key": key, "User-Agent": "metis-briefing"})
    if provider == "elevenlabs":
        if not re.fullmatch(r"[A-Za-z0-9]{10,40}", voice or ""):
            raise ValueError("Variable TTS_VOICE fehlt: bei ElevenLabs die Voice-ID einer deutschen Stimme")
        body = {"text": text, "model_id": model or ELEVEN_MODEL}
        return urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
                                      data=json.dumps(body).encode(), method="POST",
                                      headers={"Content-Type": "application/json", "Accept": "audio/mpeg",
                                               "xi-api-key": key})
    raise ValueError(f"Unbekannter Anbieter {provider!r}: google, azure oder elevenlabs")


def audio(provider: str, raw: bytes) -> bytes:
    if provider == "google":
        return base64.b64decode(json.loads(raw)["audioContent"])
    return raw


def synthesize(provider: str, text: str, voice: str, key: str, region: str = "", model: str = "",
               opener=urllib.request.urlopen) -> bytes:
    """The whole text as one MP3: the pieces are read one after the other and joined (MP3 frames can be chained)."""
    out = b""
    for piece in chunks(text, PROVIDERS[provider]["limit"]):
        req = request(provider, piece, voice, key, region, model)
        for attempt in range(3):
            try:
                with opener(req, timeout=TIMEOUT) as resp:
                    out += audio(provider, resp.read())
                break
            except urllib.error.HTTPError as e:
                detail = e.read()[:300].decode(errors="replace")
                if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise RuntimeError(f"{provider}: HTTP {e.code} – {detail}") from None
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Audio-Briefing als MP3 vorlesen lassen")
    ap.add_argument("text", help="Sprechtext, meist reports/TAG-audio.txt")
    ap.add_argument("out", help="Ziel, .mp3")
    ap.add_argument("--provider", default=os.environ.get("TTS_PROVIDER", "").strip().lower())
    ap.add_argument("--voice", default="")
    args = ap.parse_args(argv)
    provider = args.provider
    if provider not in PROVIDERS:
        print(f"Kein Anbieter gesetzt oder unbekannt ({provider!r}): Variable TTS_PROVIDER auf google, azure oder "
              "elevenlabs setzen – kein Audio.")
        return 1
    key = os.environ.get(PROVIDERS[provider]["key"], "").strip()
    if not key:
        print(f"Secret {PROVIDERS[provider]['key']} fehlt – kein Audio.")
        return 1
    voice = args.voice.strip() or os.environ.get("TTS_VOICE", "").strip() or PROVIDERS[provider]["voice"] or ""
    text = open(args.text, encoding="utf-8").read()
    try:
        mp3 = synthesize(provider, text, voice, key, os.environ.get("AZURE_SPEECH_REGION", "").strip(),
                         os.environ.get("TTS_MODEL", "").strip())
    except (ValueError, RuntimeError, OSError, KeyError, json.JSONDecodeError) as e:
        print(f"Audio fehlgeschlagen: {e}")
        return 1
    with open(args.out, "wb") as f:
        f.write(mp3)
    print(f"Audio: {provider}, Stimme {voice}, {len(text)} Zeichen, {len(mp3) // 1024} KB → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
