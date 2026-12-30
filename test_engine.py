import unittest
from email.message import EmailMessage

from engine import guard, match


class Rules(unittest.TestCase):
    def setUp(self):
        self.r = dict(
            priority=3,
            enabled=True,
            target="@example.org",
            id=1,
            start=0,
            end=100,
            keyword="报价",
        )
        self.m = EmailMessage()
        self.m["From"] = "client@example.org"
        self.m["Message-ID"] = "<test@example.org>"
        self.m["Subject"] = "报价"

    def test_exact_domain(self):
        for email in ["a@example.org.cn", "a@sub.example.org", "a@notexample.org"]:
            self.assertIsNone(match([self.r], email, "报价", 50))
        self.assertEqual(match([self.r], "a@example.org", "请报价", 50), self.r)

    def test_priority(self):
        exact = dict(self.r, target="client@example.org", id=2, priority=1)
        self.assertEqual(
            match([self.r, exact], "client@example.org", "报价", 20), exact
        )
        self.assertEqual(
            match([self.r, exact], "other@example.org", "报价", 20), self.r
        )

    def test_window(self):
        for t in [-1, 100, 150]:
            self.assertIsNone(match([self.r], "a@example.org", "报价", t))
        self.assertIsNone(
            match([dict(self.r, enabled=False)], "a@example.org", "报价", 50)
        )
        self.assertIsNone(match([self.r], "a@example.org", "其他", 50))

    def test_no_expiration(self):
        rule = dict(self.r, start=60, end=None)
        for t in [60, 4102444800, 7258118400]:
            self.assertEqual(match([rule], "a@example.org", "报价", t), rule)
        self.assertIsNone(match([rule], "a@example.org", "报价", 59))
        rule["enabled"] = False
        self.assertIsNone(match([rule], "a@example.org", "报价", 70))

    def test_prevention(self):
        self.assertFalse(guard(self.m, "receiver@example.org"))
        self.assertTrue(guard(self.m, "CLIENT@example.org"))
        for k, v in [
            ("Auto-Submitted", "auto-replied"),
            ("X-Autoreply", "yes"),
            ("Return-Path", "<>"),
            ("Precedence", "bulk"),
            ("List-Id", "abc"),
            ("Reply-To", "other@example.org"),
            ("Authentication-Results", "mx; dmarc=fail"),
        ]:
            self.m[k] = v
            self.assertTrue(guard(self.m, "receiver@example.org"), k)
            del self.m[k]

    def test_cross_mailbox(self):
        self.assertEqual(match([self.r], "client@example.org", "报价", 50), self.r)
        self.assertFalse(guard(self.m, "other@example.net", outlook=True))
        self.assertTrue(guard(self.m, "client@example.org", outlook=True))
        self.m["X-Auto-Response-Suppress"] = "All"
        self.assertTrue(guard(self.m, "other@example.net", outlook=True))

    def test_system(self):
        self.m.replace_header("From", "no-reply@example.org")
        self.assertTrue(guard(self.m, "receiver@example.org"))


if __name__ == "__main__":
    unittest.main()
