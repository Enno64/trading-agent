import base64

from depot import absender
from tests.support import TempRoot


def raw(headers: str) -> str:
    return base64.urlsafe_b64encode((headers + "\r\n\r\nHallo").encode()).decode()


GOOD = ("Authentication-Results: mx.google.com;\r\n dkim=pass header.i=@nutzer.example;\r\n spf=pass smtp.mailfrom=a@nutzer.example;\r\n"
        " dmarc=pass (p=NONE) header.from=nutzer.example\r\nFrom: a@nutzer.example\r\nSubject: Hinweis")


class AbsenderTest(TempRoot):
    def test_gmail_check_passes(self):
        self.assertEqual(absender.check(raw(GOOD), "nutzer.example"), (True, "DKIM und DMARC bestanden"))
        self.assertTrue(absender.check('{"raw": "%s"}' % raw(GOOD), "@nutzer.example")[0])        # saved tool result

    def test_failures_count_as_unknown(self):
        self.assertFalse(absender.check(raw(GOOD.replace("dmarc=pass", "dmarc=fail")), "nutzer.example")[0])
        self.assertIn("Absender-Domain", absender.check(raw(GOOD), "andere.example")[1])
        self.assertFalse(absender.check(raw("From: a@nutzer.example"), "nutzer.example")[0])          # no check at all
        forged = "Authentication-Results: evil.example; dkim=pass; dmarc=pass header.from=nutzer.example\r\n" + GOOD
        self.assertIn("nicht von Gmail", absender.check(raw(forged), "nutzer.example")[1])         # topmost counts
        self.assertEqual(absender.check("!!!", "nutzer.example"), (False, "Rohfassung nicht lesbar"))
