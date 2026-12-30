import unittest
from email.message import EmailMessage

from engine import guard


class DirectMail(unittest.TestCase):
    def setUp(self):
        self.sender = "staff@example.org"
        self.opts = {
            "recipient": "test@outlook.com",
            "corporate_domain": "example.org",
            "outlook": True,
        }
        self.m = EmailMessage()
        self.m["From"] = self.sender
        self.m["To"] = self.opts["recipient"]
        self.m["Message-ID"] = "<mail@example.org>"
        self.m["Authentication-Results"] = (
            "mx.microsoft.com 1; spf=pass (sender IP) smtp.mailfrom=ha.d.sender-sib.com; "
            "dkim=pass (verified) header.d=example.org;dmarc=pass action=none header.from=example.org"
        )
        for field in (
            "List-Unsubscribe",
            "List-Unsubscribe-Post",
            "X-Mailin-EID",
            "X-Sib-ID",
        ):
            self.m[field] = "present"

    def test_direct(self):
        self.assertFalse(guard(self.m, **self.opts))
        self.opts["outlook"] = False
        self.assertTrue(guard(self.m, **self.opts))

    def test_auth(self):
        auth = str(self.m["Authentication-Results"])
        for token in (
            "mx.microsoft.com",
            "spf=pass",
            "dkim=pass",
            "dmarc=pass",
            "sender-sib.com",
            "header.d=example.org",
            "header.from=example.org",
        ):
            self.m.replace_header(
                "Authentication-Results", auth.replace(token, token + ".other")
            )
            self.assertTrue(guard(self.m, **self.opts), token)
        self.m.replace_header("Authentication-Results", auth)
        self.m["Authentication-Results"] = auth
        self.assertTrue(guard(self.m, **self.opts))

    def test_suppression(self):
        for k, v in [
            ("List-Id", "list"),
            ("Auto-Submitted", "auto-replied"),
            ("X-Autoreply", "yes"),
            ("X-Auto-Response-Suppress", "All"),
            ("Precedence", "bulk"),
            ("Cc", "other@example.org"),
            ("Reply-To", "other@example.org"),
        ]:
            self.m[k] = v
            self.assertTrue(guard(self.m, **self.opts), k)
            del self.m[k]
        self.m.replace_header("To", "another@outlook.com")
        self.assertTrue(guard(self.m, **self.opts))
