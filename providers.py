import base64
import richmail
import email
from mailfiles import graph_files, smtp_files, mime_files, outlook_files
import imaplib
import ipaddress
import socket
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from urllib.parse import quote, urlsplit

import httpx
import msal
from cryptography.fernet import Fernet

vault = Fernet(os.environ["HUB_KEY"])


def seal(value):
    return vault.encrypt(value.encode()).decode()


def reveal(value):
    return vault.decrypt(value.encode()).decode()


HOST = os.environ["HUB_ORIGIN"]
AUTH = os.getenv("HUB_AUTH", "corporate")
if AUTH not in ("corporate", "accounts"):
    raise ValueError("Unknown HUB_AUTH")
INDEPENDENT = AUTH == "accounts"
DOMAIN = "" if INDEPENDENT else os.environ["MAIL_DOMAIN"]
MAIL = "" if INDEPENDENT else os.environ["MAIL_HOST"]


def company_hosts(path):
    if not path:
        return {}
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("Invalid enterprise domain mapping")
    hosts = {}
    for domain, entry in config.items():
        if (not isinstance(entry, dict) or domain in ("qq.com", "163.com")
                or entry.get("port") not in (465, 587)
                or not all(isinstance(v, str) and len(v) <= 253 and
                           re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", v)
                           for v in (domain, entry.get("imap"), entry.get("smtp")))):
            raise ValueError("Invalid enterprise domain or mail server")
        hosts[domain] = (entry["imap"], entry["smtp"], entry["port"])
    return hosts


COMPANIES = company_hosts(os.getenv("HUB_DOMAINS")) if INDEPENDENT else {}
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


def graph(token, path, method=None, *, rich=False, **kw):
    url = "https://graph.microsoft.com/v1.0/me" + path
    if path.startswith("https://"):
        parsed = urlsplit(path)
        if (parsed.netloc != "graph.microsoft.com" or parsed.fragment
                or not parsed.path.startswith("/v1.0/") or method or "json" in kw):
            raise ValueError("invalid Graph continuation")
        url = path
    res = httpx.request(
        method or ("POST" if "json" in kw else "GET"),
        url,
        headers={
            "Authorization": "Bearer " + token,
            "Prefer": 'outlook.body-content-type="html"' if rich else 'outlook.body-content-type="text"',
        },
        timeout=90 if "/attachments" in path else 18,
        **kw,
    )
    res.raise_for_status()
    return res.json() if res.content else {}


WRITE_SCOPES = SCOPES + ["Mail.ReadWrite"]


class ConsentRequired(Exception):
    pass


def public_client(client_id, cache):
    return msal.PublicClientApplication(
        client_id, token_cache=cache, timeout=15,
        authority="https://login.microsoftonline.com/common",
    )


def access(a, c, *, write=False):
    cache = msal.SerializableTokenCache()
    cache.deserialize(reveal(a["secret"]))
    app = public_client(a["client_id"], cache) if a.get("client_id") else microsoft(cache)
    result = app.acquire_token_silent(
        WRITE_SCOPES if write else SCOPES, account=app.get_accounts()[0]
    )
    if write and (not result or not result.get("access_token")):
        raise ConsentRequired()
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


def custom_secret(email_address, password, imap, smtp, port):
    settings = {"email": email_address, "secret": seal(password), "port": port}
    if port not in (465, 587):
        raise ValueError("请选择加密 SMTP 端口")
    for name, host in (("imap", imap), ("smtp", smtp)):
        host = host.strip().lower()
        if len(host) > 253 or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host
        ):
            raise ValueError("请输入完整服务器域名，不含协议和端口")
        settings[name] = host
    return seal(json.dumps(settings))


def connection_account(a):
    if a["kind"] != "imap" or "imap" in a:
        return a
    settings = json.loads(reveal(a["secret"]))
    if settings["email"] != a["email"]:
        raise ValueError("邮箱配置与地址不符")
    return {**a, **settings}


def public_socket(host, port, timeout):
    # Connect to the validated address directly. TLS still checks the original hostname.
    results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for _, _, _, _, target in results:
        ip = ipaddress.ip_address(target[0])
        if not ip.is_global or ip.is_multicast or (ip.version == 6 and ip.is_site_local):
            raise ValueError("仅支持公网邮件服务器")
        if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo
                                or ip in ipaddress.ip_network("64:ff9b::/96")):
            raise ValueError("不支持过渡地址")
    for family, kind, proto, _, target in results:
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(timeout)
            sock.connect(target)
            return sock
        except OSError:
            sock.close()
    raise OSError("无法连接邮件服务器")


class PublicIMAP(imaplib.IMAP4_SSL):
    def _create_socket(self, timeout):
        sock = public_socket(self.host, self.port, timeout)
        return self.ssl_context.wrap_socket(sock, server_hostname=self.host)


class PublicSMTP(smtplib.SMTP):
    def _get_socket(self, host, port, timeout):
        return public_socket(host, port, timeout)


class PublicSMTPS(smtplib.SMTP_SSL):
    def _get_socket(self, host, port, timeout):
        sock = public_socket(host, port, timeout)
        return self.context.wrap_socket(sock, server_hostname=host)


def endpoint(a):
    if a["kind"] == "company":
        return COMPANIES[a["email"].rsplit("@", 1)[1]]
    if a["kind"] == "imap":
        return a["imap"], a["smtp"], a["port"]
    return servers[a["kind"]]


@contextmanager
def inbox(a, *, readonly=True):
    a = connection_account(a)
    client = PublicIMAP if INDEPENDENT and a["kind"] == "imap" else imaplib.IMAP4_SSL
    with client(
        endpoint(a)[0], 993, ssl_context=tls, timeout=12
    ) as conn:
        conn.sock.settimeout(16)
        conn.login(a["email"], reveal(a["secret"]))
        if a["kind"] == "163":
            conn._simple_command(
                "ID", '("name" "MailFlow" "version" "1.0" "vendor" "MailFlow")'
            )
        if conn.select("INBOX", readonly=readonly)[0] != "OK":
            raise ValueError()
        yield conn


class PartialDelivery(Exception):
    pass


def upload_file(token, path, file):
    if file["size"] < 3 * 1024 * 1024:
        graph(token, path, json=graph_files([file])[0])
        return
    item = dict(attachmentType="file", name=file["name"], size=file["size"])
    session = graph(token, path + "/createUploadSession", json={"AttachmentItem": item})
    url = session["uploadUrl"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in ("outlook.office.com", "outlook.office365.com"):
        raise ValueError("unexpected upload host")
    raw = base64.b64decode(file["data"], validate=True)
    step = 320 * 1024 * 10
    # The session URL is pre-authorized. Never forward the Graph bearer token.
    with httpx.Client(timeout=90, follow_redirects=False) as client:
        for start in range(0, len(raw), step):
            end = min(start + step, len(raw))
            response = client.put(url, content=raw[start:end], headers={
                "Content-Type": "application/octet-stream",
                "Content-Range": f"bytes {start}-{end-1}/{len(raw)}",
            })
            response.raise_for_status()
            if end == len(raw):
                if response.status_code != 201:
                    raise ValueError("incomplete upload")
            elif response.json()["nextExpectedRanges"][0].split("-")[0] != str(end):
                raise ValueError("unexpected upload offset")


def send(a, c, to="", subject="", body="", mid="", files=(), *, html="", cc=(), bcc=()):
    automatic = bool(mid)
    if isinstance(to, str):
        to = [to] if to else []
    if a["kind"] == "outlook":
        msg = dict(subject=subject, body=dict(contentType="HTML" if html else "Text", content=html or body))
        for name, group in (("toRecipients", to), ("ccRecipients", cc), ("bccRecipients", bcc)):
            if group:
                msg[name] = [dict(emailAddress=dict(address=addr)) for addr in group]
        if automatic:
            msg["internetMessageHeaders"] = [
                dict(name="X-Auto-Response-Suppress", value="All"),
                dict(name="X-Autoreply", value="yes"),
            ]
        # Keep a margin for the attachment metadata and request envelope.
        if files and sum(len(f["data"]) for f in files) + len(json.dumps(msg)) > 3800000:
            token = access(a, c, write=True)
            draft = graph(token, "/messages", json=msg)
            path = "/messages/" + quote(draft["id"], safe="")
            try:
                for f in files:
                    upload_file(token, path + "/attachments", f)
            except Exception:
                try:
                    graph(token, path, method="DELETE")
                except Exception:
                    pass
                raise
            graph(token, path + "/send", method="POST")
            return
        if files:
            msg["attachments"] = graph_files(files)
        graph(access(a, c), "/sendMail", json={"message": msg})
        return
    a = connection_account(a)
    _, host, port = endpoint(a)
    public = INDEPENDENT and a["kind"] == "imap"
    implicit = PublicSMTPS if public else smtplib.SMTP_SSL
    starttls = PublicSMTP if public else smtplib.SMTP
    with (
        implicit(host, port, timeout=16, context=tls)
        if port == 465
        else starttls(host, port, timeout=16)
    ) as smtp:
        if port == 587:
            smtp.starttls(context=tls)
        smtp.login(a["email"], reveal(a["secret"]))
        if not to:
            return
        m = EmailMessage()
        m["From"] = a["email"]
        m["To"] = ", ".join(to)
        if cc:
            m["Cc"] = ", ".join(cc)
        m["Subject"] = subject
        m["Date"] = formatdate(localtime=True)
        m["Message-ID"] = make_msgid(domain=a["email"].split("@")[1])
        if automatic:
            m["Auto-Submitted"] = "auto-replied"
            m["In-Reply-To"] = mid
            m["X-Auto-Response-Suppress"] = "All"
        m.set_content(body)
        if html:
            m.add_alternative(html, subtype="html")
        if files:
            smtp.sock.settimeout(120)
        smtp_files(m, files)
        if smtp.send_message(m, to_addrs=[*to, *cc, *bcc]):
            raise PartialDelivery()


def checkpoint(c, a, value):
    c.execute("update accounts set cursorval=%s where id=%s", (value, a["id"]))


def graph_list(a, c):
    # Bound the query before fetching page one. New arrivals belong to the next
    # scan. Replay an overlap for delayed indexing and timestamp ties.
    end = int(time.time())
    cursor = a["cursorval"] or ""
    since = int(cursor[3:]) if cursor.startswith("g1:") else max(end - 86400, int(a["created"]))
    since = max(0, min(since, end) - 300)

    def utc(t):
        return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    token = access(a, c)
    path = "/mailFolders/inbox/messages"
    params = {"$top": 50, "$orderby": "receivedDateTime asc",
              "$filter": f"receivedDateTime ge {utc(since)} and receivedDateTime lt {utc(end)}",
              "$select": "id,receivedDateTime,internetMessageHeaders"}
    seen = set()
    while True:
        page = graph(token, path, params=params) if params else graph(token, path)
        for item in page["value"]:
            raw = "\r\n".join(
                h["name"] + ": " + h["value"]
                for h in item.get("internetMessageHeaders", [])
            )
            yield (item["id"], datetime.fromisoformat(item["receivedDateTime"].replace("Z","+00:00")).timestamp(),
                   email.message_from_string(raw, policy=policy.default))
        link = page.get("@odata.nextLink")
        if not link:
            break
        url = urlsplit(link)
        if (url.scheme != "https" or url.netloc.lower() != "graph.microsoft.com"
                or not url.path.lower().endswith("/messages")
                or not url.query or url.fragment or url.query in seen):
            raise ValueError("invalid Graph continuation")
        seen.add(url.query)
        path = link
        params = None
    # Only advance after the caller processed the final item successfully.
    checkpoint(c, a, "g1:" + str(end))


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
        if previous != validity and len(ids) > 40:
            # Preserve the recent preview, plus all mail eligible for a new rule
            # even on first sync or a UIDVALIDITY reset. IMAP SINCE uses local dates.
            day = datetime.fromtimestamp(time.time() - 2*86400, timezone.utc)
            month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[day.month-1]
            code, recent = im.uid("search", None, "SINCE", f"{day.day:02}-{month}-{day.year}")
            if code != "OK":
                raise ValueError("IMAP recent search failed")
            ids = sorted(set(ids[-40:]).union(map(int, recent[0].split())))
        if not ids and previous != validity:
            checkpoint(c, a, validity + ":0")
        for offset in range(0, len(ids), 50):
            wanted = ids[offset:offset+50]
            code, rows = im.uid("fetch", ",".join(map(str, wanted)), "(UID INTERNALDATE BODY.PEEK[HEADER])")
            if code != "OK":
                raise ValueError()
            batch = {}
            for row in rows:
                if not isinstance(row, tuple):
                    continue
                n = int(re.search(rb"UID (\d+)", row[0])[1])
                if n in wanted:
                    batch[n] = (time.mktime(imaplib.Internaldate2tuple(row[0])),
                                email.message_from_bytes(row[1], policy=policy.default))
            for n in wanted:
                if n not in batch:
                    # A partial FETCH must never skip over an earlier UID. If
                    # expunged, the next SEARCH will no longer include it.
                    raise ValueError("incomplete IMAP fetch")
                yield validity + ":" + str(n), *batch[n]


def read(a, c, rid, folder="inbox", *, detail=False, selected=None):
    if a["kind"] == "outlook":
        token = access(a, c)
        if selected is not None:
            return outlook_files(graph, token, rid, selected)
        row = graph(token, "/messages/" + quote(rid, safe=""),
                    params={"$select": "body,hasAttachments"}, rich=detail)
        text = row["body"]["content"][:150000]
        if not detail:
            return text
        html = richmail.clean(text) if row["body"].get("contentType", "").lower() == "html" else ""
        if html:
            text = richmail.plain(html)[:150000]
        files, warning = [], ""
        if row.get("hasAttachments"):
            try:
                files = outlook_files(graph, token, rid)
                if not files:
                    warning = "此附件类型请在原邮箱查看"
            except Exception:
                warning = "附件列表读取失败，请重试或到原邮箱查看"
        return dict(body=text, html=html, files=files, warning=warning)
    validity, n = rid.split(":")
    with inbox(a) as im:
        select_folder(im, folder)
        if validity != im.response("UIDVALIDITY")[1][0].decode():
            raise ValueError()
        limit = 40 * 1024 * 1024 if detail or selected is not None else 2097152
        row = im.uid("fetch", n, f"(RFC822.SIZE BODY.PEEK[]<0.{limit}>)")[1][0]
        full = email.message_from_bytes(row[1], policy=policy.default)
        size = re.search(rb"RFC822.SIZE (\d+)", row[0])
        partial = (int(size[1]) if size else len(row[1])) > len(row[1]) or (not size and len(row[1]) == limit)
        if selected is not None:
            if partial:
                raise ValueError()
            return mime_files(full, selected)
        text = plain_body(full)
        if not detail:
            return text
        part = full.get_body(preferencelist=("html",))
        html = richmail.clean(part.get_content()[:150000]) if part and not part.get_filename() else ""
        return dict(body=text, html=html, files=[] if partial else mime_files(full),
                    warning="邮件过大，请到原邮箱查看完整正文及附件" if partial else "")


def plain_body(full):
    m = full.get_body(preferencelist=("plain", "html"))
    if not m:
        return "无可预览的正文，请到原邮箱查看附件。"
    body = m.get_content()
    if m.get_content_type() == "text/html":
        body = richmail.plain(richmail.clean(body[:150000]))
    return body[:150000]


PAGE_SIZE = 30
FOLDERS = {
    "inbox": ("inbox",),
    "drafts": ("drafts", "draft", "草稿箱"),
    "sentitems": ("sent", "sent messages", "sent items", "已发送", "已发送邮件"),
    "junkemail": ("junk", "spam", "junk e-mail", "垃圾邮件", "垃圾箱"),
    "deleteditems": ("trash", "deleted", "deleted items", "已删除", "已删除邮件"),
    "templates": ("templates", "模板"),
}


def select_folder(im, folder, *, readonly=True):
    import base64

    if folder == "inbox":
        return None
    names = FOLDERS[folder]
    # Only use a name returned by this mailbox's LIST, never a client-provided path.
    for row in im.list()[1]:
        if not isinstance(row, bytes):
            continue
        match = re.fullmatch(rb'\(([^)]*)\) (?:NIL|"[^"]*") "?([^"\r\n]+)"?', row)
        if not match:
            continue
        flags, raw = match.groups()
        special = ("\\" + names[0]).encode() in flags.lower().split()
        encoded = [
            "&"
            + base64.b64encode(n.encode("utf-16-be"))
            .decode()
            .rstrip("=")
            .replace("/", ",")
            + "-"
            for n in names
            if not n.isascii()
        ]
        if (
            special
            or raw.lower().decode("ascii", "ignore") in names
            or raw.decode("ascii", "ignore") in encoded
        ):
            ok, count = im.select(b'"' + raw + b'"', readonly=readonly)
            if ok != "OK":
                raise ValueError()
            return int(count[0])
    raise LookupError()


def folder_page(a, c, folder, page):
    offset = page * PAGE_SIZE
    items = []
    outgoing = folder in ("sentitems", "drafts")
    if a["kind"] == "outlook":
        if folder == "templates":
            raise LookupError()
        options = {
            "$top": PAGE_SIZE + 1,
            "$skip": offset,
            "$orderby": "receivedDateTime desc",
            "$select": "id,subject,from,toRecipients,receivedDateTime,isRead",
        }
        data = graph(
            access(a, c), "/mailFolders/" + folder + "/messages", params=options
        )["value"]
        for row in data[:PAGE_SIZE]:
            sender = (row.get("from") or {}).get("emailAddress", {})
            dest = ", ".join(
                t["emailAddress"].get("address", "")
                for t in row.get("toRecipients", [])
            )
            items.append(
                dict(
                    id=row["id"],
                    sender=sender.get("address", ""),
                    name=sender.get("name", ""),
                    to=dest,
                    subject=row.get("subject") or "",
                    unread=not row["isRead"],
                    received=datetime.fromisoformat(
                        row["receivedDateTime"]
                    ).timestamp(),
                )
            )
        return {"items": items, "more": len(data) > PAGE_SIZE}
    with inbox(a) as im:
        count = select_folder(im, folder)
        if count is None:
            count = int(im.response("EXISTS")[1][0])
        last = count - offset
        if last <= 0:
            return {"items": [], "more": False}
        first = max(1, last - PAGE_SIZE + 1)
        validity = im.response("UIDVALIDITY")[1][0].decode()
        ok, rows = im.fetch(
            f"{first}:{last}",
            "(UID FLAGS INTERNALDATE BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT)])",
        )
        if ok != "OK":
            raise ValueError()
        for row in rows:
            if not isinstance(row, tuple):
                continue
            info, raw = row
            msg = email.message_from_bytes(raw, policy=policy.default)
            name, sender = email.utils.parseaddr(str(msg.get("From", "")))
            uid = re.search(rb"UID (\d+)", info)[1].decode()
            date = imaplib.Internaldate2tuple(info)
            items.append(
                dict(
                    id=validity + ":" + uid,
                    name=name,
                    sender=sender,
                    to=str(msg.get("To", ""))[:500],
                    subject=str(msg.get("Subject", ""))[:500],
                    received=time.mktime(date) if date else 0,
                    unread=not outgoing and b"\\Seen" not in imaplib.ParseFlags(info),
                )
            )
        return {"items": list(reversed(items)), "more": first > 1}


def inbox_unread(a, c):
    if a["kind"] == "outlook":
        return int(graph(access(a, c), "/mailFolders/inbox",
                         params={"$select": "unreadItemCount"})["unreadItemCount"])
    with inbox(a) as im:
        ok, data = im.status("INBOX", "(UNSEEN)")
        match = re.search(rb"UNSEEN\s+(\d+)", data[0], re.I) if ok == "OK" and data and data[0] else None
        if match:
            return int(match[1])
        ok, data = im.search(None, "UNSEEN")
        if ok != "OK":
            raise ValueError()
        return len(data[0].split())


def mark_seen(a, c, folder, key):
    if a["kind"] == "outlook":
        try:
            graph(access(a, c, write=True), "/messages/" + quote(key, safe=""),
                  method="PATCH", json={"isRead": True}, params={"$select": "id,isRead"})
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (401, 403):
                raise ConsentRequired() from exc
            raise
        return
    validity, uid = key.split(":")
    with inbox(a, readonly=False) as im:
        select_folder(im, folder, readonly=False)
        if validity != im.response("UIDVALIDITY")[1][0].decode():
            raise ValueError()
        # Add just Seen, retaining flags set by other clients. A missing UID
        # can still return OK, so check the flags for this UID afterwards.
        if im.uid("STORE", uid, "+FLAGS.SILENT", r"(\Seen)")[0] != "OK":
            raise ValueError()
        ok, rows = im.uid("FETCH", uid, "(UID FLAGS)")
        if ok != "OK" or not any(
            isinstance(row, bytes)
            and re.search(rb"\bUID " + uid.encode() + rb"\b", row)
            and b"\\Seen" in imaplib.ParseFlags(row)
            for row in rows
        ):
            raise ValueError()
