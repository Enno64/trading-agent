"""Is a mail with the user's address as sender really from the user? Gmail's own check decides.

Anyone can put any address into "From". Gmail checks every incoming mail (SPF, DKIM, DMARC) and writes the result
into a header "Authentication-Results: mx.google.com; …" at the top of the message. The Gmail connector returns the
raw message with `messageFormat: "RAW"`; this module reads that header and nothing else.

Counted as the user only if Gmail's topmost check says dmarc=pass for the user's domain (header.from) and dkim=pass.
Everything else, including a raw message that cannot be read, counts as "nicht bestätigt": the mail is then handled
like one from an unknown sender. The domain comes from the prompt of the scheduled task, never from the repository.
"""
import base64
import binascii
import email
import json
import re
from pathlib import Path

GOOGLE = "mx.google.com"


def _raw_bytes(text: str) -> bytes | None:
    """The MIME message from a saved tool result (JSON with "raw"), a bare base64url string or a prefix of one."""
    text = text.strip()
    if text.startswith("{"):
        try:
            text = str(json.loads(text).get("raw") or "")
        except (json.JSONDecodeError, AttributeError):
            return None
    text = re.sub(r"\s+", "", text)
    text = text[: len(text) - len(text) % 4]            # a cut-off copy still decodes up to the last full block
    try:
        return base64.urlsafe_b64decode(text) if text else None
    except (binascii.Error, ValueError):
        return None


def check(text: str, domain: str) -> tuple[bool, str]:
    """(confirmed, reason) for the raw message in text and the user's mail domain."""
    data = _raw_bytes(text)
    domain = domain.strip().lower().lstrip("@")
    if not data or not domain:
        return False, "Rohfassung nicht lesbar"
    head = data.split(b"\r\n\r\n", 1)[0].split(b"\n\n", 1)[0]
    msg = email.message_from_bytes(head + b"\r\n\r\n")
    results = [str(h) for h in msg.get_all("Authentication-Results") or []]
    if not results:
        return False, "keine Prüfergebnisse von Gmail im Kopf"
    top = re.sub(r"\s+", " ", results[0])
    if not top.lower().startswith(GOOGLE):
        return False, "oberste Prüfung stammt nicht von Gmail"
    dmarc = re.search(r"dmarc=(\w+)[^;]*?header\.from=([\w.-]+)", top, re.I)
    dkim = re.search(r"dkim=(\w+)", top, re.I)
    if not dmarc or dmarc.group(1).lower() != "pass":
        return False, f"DMARC {dmarc.group(1) if dmarc else 'fehlt'}"
    if dmarc.group(2).lower() != domain:
        return False, f"Absender-Domain {dmarc.group(2)} statt {domain}"
    if not dkim or dkim.group(1).lower() != "pass":
        return False, f"DKIM {dkim.group(1) if dkim else 'fehlt'}"
    return True, "DKIM und DMARC bestanden"


def check_file(path: str, domain: str) -> tuple[bool, str]:
    try:
        return check(Path(path).read_text(encoding="utf-8"), domain)
    except OSError:
        return False, "Datei nicht lesbar"
