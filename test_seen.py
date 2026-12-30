import os
import unittest
from unittest.mock import patch, MagicMock
from contextlib import nullcontext


class Seen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import msal
            from cryptography.fernet import Fernet
        except ImportError:
            raise unittest.SkipTest("Install provider dependencies to run mail tests")
        with patch.dict(os.environ, HUB_KEY=Fernet.generate_key().decode(),
                        HUB_ORIGIN="https://example.org", MAIL_DOMAIN="example.org",
                        MAIL_HOST="mail.example.org"):
            import providers
            cls.p = providers

    def test_seen_only(self):
        im = MagicMock()
        im.response.return_value = ("UIDVALIDITY", [b"42"])
        im.uid.side_effect = [("OK", []), ("OK", [rb"1 (UID 17 FLAGS (\Flagged \Seen))"])]
        with patch.object(self.p, "inbox", return_value=nullcontext(im)):
            self.p.mark_seen({"kind":"qq"}, None, "inbox", "42:17")
        self.assertEqual(im.uid.call_args_list[0].args, ("STORE","17","+FLAGS.SILENT",r"(\Seen)"))

    def test_wrong_generation(self):
        im = MagicMock()
        im.response.return_value = ("UIDVALIDITY", [b"43"])
        with patch.object(self.p, "inbox", return_value=nullcontext(im)):
            with self.assertRaises(ValueError):
                self.p.mark_seen({"kind":"163"}, None, "inbox", "42:17")
        im.uid.assert_not_called()

    def test_graph(self):
        a = {"kind":"outlook"}
        with patch.object(self.p, "access", return_value="mock"), patch.object(self.p.httpx, "request") as call:
            self.p.mark_seen(a, None, "inbox", "x/y")
            self.assertEqual(call.call_args.args[0],"PATCH")
            self.assertTrue(call.call_args.args[1].endswith("/messages/x%2Fy"))
            self.assertEqual(call.call_args.kwargs["json"], {"isRead":True})
            self.p.send(a,None,"test@example.org","subject","text")
            self.assertEqual(call.call_args.args[0],"POST")
            self.assertTrue(call.call_args.args[1].endswith("/sendMail"))
        self.assertTrue({"Mail.Send","Mail.ReadWrite"}.issubset(self.p.WRITE_SCOPES))
