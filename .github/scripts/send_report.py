"""Sends one report as HTML e-mail: the daily update (Metis) or the weekly review (Mnemosyne).
Run by .github/workflows/bericht.yml, never by the daily run.

Recipient and credentials come only from GitHub secrets, so nothing in the repository can redirect the mail.

    python .github/scripts/send_report.py reports/TAG.html [--audio briefing.mp3]
    python .github/scripts/send_report.py --probe sample.mp3 --label "Google · de-DE-…"   (voice sample, hoerprobe.yml)
"""
import argparse
import os
import re
import smtplib
import ssl
import sys
from email.message import EmailMessage
from pathlib import Path


ASSETS = Path(__file__).resolve().parents[2] / "assets"
SENDERS = ("Metis", "Mnemosyne")                 # the sender name follows the title, nothing else
LOGOS = {"metis-logo": "metis-96.png", "mnemosyne-logo": "mnemosyne-96.png",
         "hyperion-logo": "hyperion-96.png"}
SENDER_LOGOS = ("metis-logo", "mnemosyne-logo")    # Metis stands in for a missing sender logo, never for Hyperion's


def _logo(cid: str) -> Path | None:
    for name in (LOGOS[cid],) + ((LOGOS["metis-logo"],) if cid in SENDER_LOGOS else ()):
        if (ASSETS / name).exists():
            return ASSETS / name
    return None


def build(html_path: str, user: str, to: str) -> EmailMessage:
    html_file = Path(html_path)
    html = html_file.read_text(encoding="utf-8")
    md_file = html_file.with_suffix(".md")
    text = md_file.read_text(encoding="utf-8") if md_file.exists() else "Der Bericht ist als HTML angehängt."
    title = re.search(r"<title>(.*?)</title>", html, re.S)
    subject = title.group(1).replace("&amp;", "&").strip() if title else f"Tagesupdate {html_file.stem}"

    sender = next((s for s in SENDERS if subject.startswith(s)), "Metis")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{sender} <{user}>"
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    for cid in LOGOS:                                        # the logo travels inside the mail
        logo = _logo(cid)
        if f"cid:{cid}" in html and logo:
            msg.get_payload()[1].add_related(logo.read_bytes(), "image", "png", cid=f"<{cid}>",
                                             filename=f"{cid.split('-')[0]}.png")
    return msg


def credentials() -> tuple[str, str, str] | None:
    """MAIL_USERNAME, MAIL_PASSWORD and MAIL_TO from the GitHub secrets, or None if one is missing."""
    user, password, to = (os.environ.get(k, "").strip() for k in ("MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_TO"))
    if not (user and password and to):
        print("Secrets MAIL_USERNAME, MAIL_PASSWORD oder MAIL_TO fehlen – keine Mail verschickt.")
        return None
    return user, password, to


def deliver(msg: EmailMessage, user: str, password: str) -> None:
    host = os.environ.get("MAIL_SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("MAIL_SMTP_PORT", "465"))
    with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context()) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)
    print(f"Verschickt: {msg['Subject']}")


def attach_audio(msg: EmailMessage, mp3: Path, name: str) -> None:
    """The audio briefing as an MP3 attachment."""
    msg.add_attachment(mp3.read_bytes(), maintype="audio", subtype="mpeg", filename=name)


def probe(mp3: Path, label: str, user: str, to: str) -> EmailMessage:
    """A voice sample: the newest speech text read by one voice, to compare voices before choosing one."""
    msg = EmailMessage()
    msg["Subject"] = f"Metis · Hörprobe {label}"
    msg["From"] = f"Metis <{user}>"
    msg["To"] = to
    msg.set_content(f"Hörprobe für das Audio-Briefing: {label}.\n\nGelesen wird der neueste Sprechtext aus reports/. "
                    "Gefällt die Stimme, in GitHub unter Settings → Secrets and variables → Actions die Variablen "
                    "TTS_PROVIDER und TTS_VOICE entsprechend setzen.")
    attach_audio(msg, mp3, "Metis-Hoerprobe.mp3")
    return msg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Bericht oder Hörprobe per Mail senden")
    ap.add_argument("html", nargs="?", help="reports/TAG.html")
    ap.add_argument("--audio", help="MP3 des Audio-Briefings als Anhang (fehlt die Datei, geht die Mail ohne)")
    ap.add_argument("--probe", help="MP3 einer Hörprobe, als eigene Mail")
    ap.add_argument("--label", default="", help="Anbieter und Stimme der Hörprobe")
    args = ap.parse_args(argv)
    cred = credentials()
    if cred is None:
        return 0
    user, password, to = cred
    if args.probe:
        deliver(probe(Path(args.probe), args.label, user, to), user, password)
        return 0
    msg = build(args.html, user, to)
    if args.audio and Path(args.audio).is_file():
        attach_audio(msg, Path(args.audio), f"Metis-Briefing-{Path(args.html).stem}.mp3")
    deliver(msg, user, password)
    return 0


if __name__ == "__main__":
    sys.exit(main())
