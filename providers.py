import email
import imaplib
import os
from pathlib import Path
import re
import smtplib
import ssl
import time
from contextlib import contextmanager
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from html.parser import HTMLParser
from urllib.parse import quote

import httpx
import msal
from cryptography.fernet import Fernet

vault = Fernet(os.environ["HUB_KEY"])


def seal(value):
    return vault.encrypt(value.encode()).decode()


def reveal(value):
    return vault.decrypt(value.encode()).decode()


HOST = os.environ["HUB_ORIGIN"]
DOMAIN = os.environ["MAIL_DOMAIN"]
MAIL = os.environ["MAIL_HOST"]
SCOPES = ["User.Read", "Mail.Read", "Mail.Send"]


def microsoft_credential():
    thumbprint = os.getenv("MS_THUMBPRINT")
    if not thumbprint:
        return os.getenv("MS_SECRET")
    key = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "ms-client.key"
    return {"private_key": key.read_text(encoding="ascii"), "thumbprint": thumbprint}


READY = bool(os.getenv("MS_ID") and microsoft_credential())


def microsoft(cache):
    return msal.ConfidentialClientApplication(
        os.environ["MS_ID"],
        client_credential=microsoft_credential(),
        token_cache=cache,
        authority="https://login.microsoftonline.com/common",
        timeout=12,
    )


def graph(token, path, **kw):
    res = httpx.request(
        "POST" if "json" in kw else "GET",
        "https://graph.microsoft.com/v1.0/me" + path,
        headers={
            "Authorization": "Bearer " + token,
            "Prefer": 'outlook.body-content-type="text"',
        },
        timeout=18,
        **kw,
    )
    res.raise_for_status()
    return res.json() if res.content else {}


def access(a, c):
    cache = msal.SerializableTokenCache()
    cache.deserialize(reveal(a["secret"]))
    app = microsoft(cache)
    result = app.acquire_token_silent(SCOPES, account=app.get_accounts()[0])
    if cache.has_state_changed:
        c.execute(
            "update accounts set secret=%s where id=%s and secret=%s",
            (seal(cache.serialize()), a["id"], a["secret"]),
        )
    return result["access_token"]


servers = {
    "corp": (MAIL, MAIL, 587),
    "qq": ("imap.qq.com", "smtp.qq.com", 465),
    "163": ("imap.163.com", "smtp.163.com", 465),
}
tls = ssl.create_default_context()
imaplib.Commands["ID"] = ("AUTH", "NONAUTH")


@contextmanager
def inbox(a):
    with imaplib.IMAP4_SSL(
        servers[a["kind"]][0], 993, ssl_context=tls, timeout=12
    ) as conn:
        conn.sock.settimeout(16)
        conn.login(a["email"], reveal(a["secret"]))
        if a["kind"] == "163":
            conn._simple_command(
                "ID", '("name" "MailFlow" "version" "1.0" "vendor" "MailFlow")'
            )
        if conn.select("INBOX", readonly=True)[0] != "OK":
            raise ValueError()
        yield conn


def send(a, c, to="", subject="", body="", mid=""):
    automatic = bool(mid)
    if a["kind"] == "outlook":
        msg = dict(
            subject=subject,
            body=dict(contentType="Text", content=body),
            toRecipients=[dict(emailAddress=dict(address=to))],
        )
        if automatic:
            msg["internetMessageHeaders"] = [
                dict(name="X-Auto-Response-Suppress", value="All"),
                dict(name="X-Autoreply", value="yes"),
            ]
        graph(access(a, c), "/sendMail", json={"message": msg})
        return
    _, host, port = servers[a["kind"]]
    with (
        smtplib.SMTP_SSL(host, port, timeout=16, context=tls)
        if port == 465
        else smtplib.SMTP(host, port, timeout=16)
    ) as smtp:
        if port == 587:
            smtp.starttls(context=tls)
        smtp.login(a["email"], reveal(a["secret"]))
        if not to:
            return
        m = EmailMessage()
        m["From"] = a["email"]
        m["To"] = to
        m["Subject"] = subject
        m["Date"] = formatdate(localtime=True)
        m["Message-ID"] = make_msgid(domain=a["email"].split("@")[1])
        if automatic:
            m["Auto-Submitted"] = "auto-replied"
            m["In-Reply-To"] = mid
            m["X-Auto-Response-Suppress"] = "All"
        m.set_content(body)
        smtp.send_message(m)


def graph_list(a, c):
    token = access(a, c)
    options = {
        "$top": 50,
        "$orderby": "receivedDateTime desc",
        "$select": "id,receivedDateTime,internetMessageHeaders",
    }
    for item in reversed(
        graph(token, "/mailFolders/inbox/messages", params=options)["value"]
    ):
        raw = "\r\n".join(
            h["name"] + ": " + h["value"]
            for h in item.get("internetMessageHeaders", [])
        )
        yield (
            item["id"],
            datetime.fromisoformat(item["receivedDateTime"]).timestamp(),
            email.message_from_string(raw, policy=policy.default),
        )


def headers(a, c):
    if a["kind"] == "outlook":
        yield from graph_list(a, c)
        return
    with inbox(a) as im:
        validity = im.response("UIDVALIDITY")[1][0].decode()
        previous, _, uid = a["cursorval"].partition(":")
        first = int(uid) + 1 if previous == validity else 1
        code, found = im.uid("search", None, "UID", str(first) + ":*")
        if code != "OK":
            raise ValueError()
        ids = sorted(int(i) for i in found[0].split() if int(i) >= first)
        ids = ids[:50] if previous == validity else ids[-40:]
        if not ids:
            if previous != validity:
                c.execute(
                    "update accounts set cursorval=%s where id=%s",
                    (validity + ":0", a["id"]),
                )
            return
        code, rows = im.uid(
            "fetch", ",".join(map(str, ids)), "(UID INTERNALDATE BODY.PEEK[HEADER])"
        )
        if code != "OK":
            raise ValueError()
        batch = []
        for row in rows:
            if not isinstance(row, tuple):
                continue
            n = int(re.search(rb"UID (\d+)", row[0])[1])
            ts = time.mktime(imaplib.Internaldate2tuple(row[0]))
            batch.append(
                (n, ts, email.message_from_bytes(row[1], policy=policy.default))
            )
        for n, ts, m in sorted(batch, key=lambda x: x[0]):
            yield validity + ":" + str(n), ts, m


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def read(a, c, rid):
    if a["kind"] == "outlook":
        return graph(
            access(a, c), "/messages/" + quote(rid, safe=""), params={"$select": "body"}
        )["body"]["content"][:150000]
    validity, n = rid.split(":")
    with inbox(a) as im:
        if validity != im.response("UIDVALIDITY")[1][0].decode():
            raise ValueError()
        row = im.uid("fetch", n, "(BODY.PEEK[]<0.2097152>)")[1][0]
        m = email.message_from_bytes(row[1], policy=policy.default).get_body(
            preferencelist=("plain", "html")
        )
        if not m:
            return "无可预览的正文，请到原邮箱查看附件。"
        body = m.get_content()
        if m.get_content_type() == "text/html":
            p = Text()
            p.feed(body)
            body = "\n".join(p.parts)
        return body[:150000]
