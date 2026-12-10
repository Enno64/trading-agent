"""Ausfall-Wächter: warns by mail when the daily run of a trading day has not reached main by 23:45 Berlin.
Run by .github/workflows/ausfall.yml; the decision is made in depot/ausfall.py (tested there).

Recipient and credentials come only from GitHub secrets, as for the report mails.
"""
import os
import subprocess
import sys
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from depot import ausfall  # noqa: E402
from send_report import credentials, deliver  # noqa: E402


def main() -> int:
    subjects = subprocess.run(["git", "log", "-n", "400", "--format=%s"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.splitlines()
    day, missing = ausfall.check(os.environ.get("SCHEDULE") or None, datetime.now(timezone.utc), subjects,
                                 (os.environ.get("TAG") or "").strip() or None)
    if day is None:
        print("Dieser Zeitplan prüft heute nicht (Sommer-/Winterzeit); der andere übernimmt.")
        return 0
    if not missing:
        print(f"{day}: in Ordnung (kein Handelstag oder Tageslauf vorhanden).")
        return 0
    print(f"{day}: Tageslauf fehlt.")
    cred = credentials()
    if cred is None:
        return 1
    user, password, to = cred
    subject, text = ausfall.warning(day)
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, f"Metis <{user}>", to
    msg.set_content(text)
    deliver(msg, user, password)
    return 0


if __name__ == "__main__":
    sys.exit(main())
