import base64
import os
from contextlib import nullcontext
from email.message import EmailMessage
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import local_mail as m


class Local(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "profile.sqlite"
        with patch.dict(os.environ):
            m.initialize(self.path, m.unlock(self.path, "temporary password", True))
        self.api = m.dispatch
        with patch.object(
            m.providers, "inbox", return_value=nullcontext()
        ), patch.object(m.providers, "send"):
            self.api(
                "bind",
                dict(
                    provider="imap",
                    email="account@example.org",
                    imap="imap.example.org",
                    smtp="smtp.example.org",
                    port=587,
                    password="private-test-secret",
                ),
            )

    def test_profile(self):
        with self.assertRaises(m.Problem):
            m.unlock(self.path, "incorrect password", False)
        with m.request.store() as c:
            account = m.app.account(c, "local", 1)
            self.assertEqual(
                m.providers.endpoint(account),
                ("imap.example.org", "smtp.example.org", 587),
            )
            self.assertEqual(
                m.providers.reveal(account["secret"]), "private-test-secret"
            )
        self.assertNotIn(b"private-test-secret", self.path.read_bytes())
        self.assertNotIn("secret", self.api("state", {})["accounts"][0])
        with self.assertRaises(m.Problem):
            self.api(
                "bind",
                dict(provider="qq", email="account@example.org", password="test"),
            )

    def test_mail(self):
        with patch.object(
            m.providers, "folder_page", return_value={"items": [], "more": False}
        ):
            self.assertEqual(self.api("1/folder", dict(folder="inbox"))["items"], [])
        with patch.object(m.providers, "mark_seen") as seen:
            self.api("1/seen", dict(folder="inbox", key="1:12"))
            seen.assert_called_once()
        with patch.object(m.providers, "inbox_unread", return_value=7):
            self.assertEqual(self.api("1/unread", {}), 7)
        with patch.object(m.app, "read", return_value=("test.txt", b"hello")):
            self.assertEqual(
                base64.b64decode(
                    self.api(
                        "1/folder", dict(folder="inbox", key="1:12", attachment="0")
                    )
                ),
                b"hello",
            )
        with patch.object(m.app, "send") as send:
            self.api(
                "1/send",
                dict(
                    to="other@example.org",
                    subject="Test",
                    body="ok",
                    files=[dict(name="test.txt", data="YWJj")],
                ),
            )
            self.assertEqual(send.call_args.kwargs["files"][0]["size"], 3)

    def test_reply(self):
        data = dict(
            name="Test",
            target="@example.com",
            body="private-rule-body",
            priority=1,
            enabled=True,
            files=[dict(name="file.txt", data="YWJj")],
        )
        self.api("1/rule", data)
        state = self.api("state", {})
        rule = state["accounts"][0]["rules"][0]
        self.assertNotIn("data", rule["files"][0])
        self.assertNotIn(b"private-rule-body", self.path.read_bytes())
        self.api("1/rule", rule)
        self.assertIsNone(
            self.api("1/preview", dict(to="other@example.org", subject="test"))
        )

        def msg(i):
            letter = EmailMessage()
            letter["From"] = "sender@example.com"
            letter["Subject"] = "Test"
            letter["Message-ID"] = f"<msg{i}@example.com>"
            return (f"42:{i}", time.time(), letter)

        with patch.object(
            m.providers, "headers", return_value=[msg(1), msg(1), msg(2)]
        ), patch.object(m.worker, "send") as send:
            m.sync(1)
            send.assert_called_once()
            self.assertEqual(send.call_args.kwargs["files"][0]["data"], "YWJj")
        result = self.api("state", {})
        self.assertEqual(len(result["events"]), 2)
        self.assertEqual(result["accounts"][0]["status"], "正常")
        self.api("1/disconnect", {})
        self.assertFalse(self.api("state", {})["accounts"])
        with m.request.store() as c:
            self.assertFalse(c.execute("SELECT * FROM rules").fetchall())
