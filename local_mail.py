"""Desktop-only stdio process. No listening socket or PostgreSQL connection."""

import base64
import certifi
import email
from email.utils import parseaddr
from email import policy
import contextlib
import hashlib
import httpx
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken

SCHEMA = """
CREATE TABLE IF NOT EXISTS vault (id INTEGER PRIMARY KEY, salt BLOB, checkval BLOB);
CREATE TABLE IF NOT EXISTS accounts (
 id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT DEFAULT 'local', email TEXT UNIQUE,
 kind TEXT, secret TEXT, imap TEXT, smtp TEXT, port INTEGER, client_id TEXT,
 checked REAL DEFAULT 0, status TEXT DEFAULT '等待同步', created REAL, cursorval TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS rules (id INTEGER PRIMARY KEY AUTOINCREMENT,
 aid INTEGER REFERENCES accounts ON DELETE CASCADE, data TEXT, changed REAL, file_blob TEXT);
CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, aid INTEGER REFERENCES accounts
 ON DELETE CASCADE, remoteid TEXT, sender TEXT, subject TEXT, received REAL, UNIQUE(aid,remoteid));
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, aid INTEGER REFERENCES accounts
 ON DELETE CASCADE, mid TEXT, sender TEXT, name TEXT, result TEXT, ts REAL, reserved INTEGER,
 UNIQUE(aid,mid));
"""


class Problem(Exception):
    pass


def unlock(path, password, create):
    if not 10 <= len(password) <= 256:
        raise Problem("本地密码需为 10 至 256 个字符")
    with contextlib.closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT salt,checkval FROM vault WHERE id=1").fetchone()
        if not row and not create:
            raise Problem("未找到本地资料，请重新打开设置")
        salt = row[0] if row else os.urandom(16)
        key = base64.urlsafe_b64encode(
            hashlib.scrypt(
                password.encode(),
                salt=salt,
                n=65536,
                r=8,
                p=2,
                maxmem=134217728,
                dklen=32,
            )
        )
        box = Fernet(key)
        if row:
            try:
                box.decrypt(row[1])
            except InvalidToken:
                raise Problem("本地密码不正确")
        else:
            db.execute(
                "INSERT INTO vault VALUES (1,?,?)", (salt, box.encrypt(b"MailFlow"))
            )
        return key


def remembered_key(path, cached):
    try:
        with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT checkval FROM vault WHERE id=1").fetchone()
        key = cached.encode("ascii")
        if row and Fernet(key).decrypt(row[0]) == b"MailFlow":
            return key
    except (ValueError, InvalidToken, sqlite3.Error):
        pass
    raise Problem("自动解锁失败，请输入本地密码")


class Store:
    """Adapt shared, parameterized mailbox queries to SQLite."""

    def __init__(self, path):
        self.conn = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.conn.row_factory = self.row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA secure_delete=ON")

    @staticmethod
    def row(cursor, values):
        r = dict(zip((d[0] for d in cursor.description), values))
        if "data" in r:
            r["data"] = json.loads(providers.reveal(r["data"]))
        if r.get("kind") == "imap" and "secret" in r:
            # Bind endpoint information to the credential so editing plaintext
            # database columns cannot redirect passwords to a different host.
            r.update(json.loads(providers.reveal(r["secret"])))
        return r

    def execute(self, sql, args=()):
        sql = sql.replace("%s", "?").replace(" for update", "")
        params = [
            providers.seal(json.dumps(v.obj)) if isinstance(v, app.Jsonb) else v
            for v in args
        ]
        return self.conn.execute(sql, params)

    @contextlib.contextmanager
    def transaction(self):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            yield

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.conn.close()


def initialize(path, key):
    global app, worker, providers, request
    for k in ("MS_ID", "MS_SECRET", "MS_THUMBPRINT"):
        os.environ.pop(k, None)
    os.environ.update(
        HUB_KEY=key.decode(),
        HUB_ORIGIN="https://local.invalid",
        HUB_AUTH="corporate",
        MAIL_DOMAIN="",
        MAIL_HOST="local.invalid",
    )
    import app, worker, providers

    os.environ.pop("HUB_KEY")
    providers.vault = Fernet(key)
    providers.tls.load_verify_locations(cafile=certifi.where())
    request = app.LocalRequest(lambda: Store(path))
    with request.store() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS signatures(
            aid INTEGER PRIMARY KEY REFERENCES accounts ON DELETE CASCADE, content TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS reply_queue (
            aid INTEGER REFERENCES accounts ON DELETE CASCADE, rid TEXT,
            received REAL, headers TEXT, PRIMARY KEY(aid,rid))""")


def bind(d):
    kind = d.get("provider")
    client_id = None
    if kind == "outlook":
        client_id = str(UUID(d.get("clientId", "")))
        cache = providers.msal.SerializableTokenCache()
        ms = providers.public_client(client_id, cache)
        result = ms.acquire_token_interactive(
            scopes=providers.WRITE_SCOPES, prompt="select_account", timeout=150
        )
        if (
            not result.get("access_token")
            or "mail.readwrite" not in result.get("scope", "").lower()
        ):
            raise Problem(
                "微软未完成授权。请核对公共客户端 ID、localhost 重定向和读写权限。"
            )
        email = providers.graph(result["access_token"], "?$select=mail")["mail"].lower()
        if not app.address(email) or (d.get("expected") and d["expected"] != email):
            raise Problem("授权邮箱不匹配，原有连接未更改")
        secret = providers.seal(cache.serialize())
    else:
        auth = app.Auth.model_validate(d)
        email = auth.email.lower().strip()
        if kind not in ("imap", "qq", "163") or not app.address(email):
            raise Problem("请检查邮箱类型和地址")
        if kind != "imap" and not email.endswith("@" + kind + ".com"):
            raise Problem("邮箱地址与服务不匹配")
        if kind == "imap":
            try:
                secret = providers.custom_secret(email, auth.password, auth.imap, auth.smtp, auth.port)
            except ValueError as exc:
                raise Problem(str(exc))
        else:
            secret = providers.seal(auth.password)
        a = providers.connection_account(dict(email=email, kind=kind, secret=secret))
        try:
            with providers.inbox(a):
                pass
            providers.send(a, None)
        except Exception:
            raise Problem("连接失败，请检查 IMAP、SMTP、授权码和证书")
    with request.store() as c:
        if not c.execute(
            """INSERT INTO accounts(email,kind,secret,client_id,created)
            VALUES(?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET secret=excluded.secret,
            client_id=excluded.client_id,checked=0,status='等待同步'
            WHERE accounts.kind=excluded.kind""",
            (email, kind, secret, client_id, time.time()),
        ).rowcount:
            raise Problem("此地址已使用其他方式连接")
    wake.set()
    return True


wake = threading.Event()


class CoordinationError(Exception):
    pass


# The native host supplies the configured origin and the matching session over
# private stdin. Neither the session nor local mail is returned to a webview.
hub = None
site_file = None


def claim_reply(email, key, sender):
    session = hub
    try:
        origin = session["origin"]
        if not origin.startswith("https://") or site_file.read_text().strip().rstrip("/") != origin:
            raise CoordinationError()
        if not session.get("token"):
            raise CoordinationError()
        with httpx.Client(base_url=origin, timeout=4, follow_redirects=False,
                          verify=providers.tls, trust_env=False,
                          headers={"Origin": origin, "X-Hub": "1"},
                          cookies={"__Host-hub": session["token"]}) as client:
            boxes = client.get("/api/reply-boxes").raise_for_status().json()["boxes"]
            mailbox = app.fingerprint(email.lower())
            if not isinstance(boxes, dict):
                raise CoordinationError()
            if mailbox not in boxes:
                return True
            aid = int(boxes[mailbox])
            result = client.post(f"/api/{aid}/reply-claim",
                                 json=dict(mailbox=mailbox, mid=key, sender=sender))
            granted = result.raise_for_status().json()["granted"]
            if not isinstance(granted, bool):
                raise CoordinationError()
            return granted
    except Exception as exc:
        raise CoordinationError() from exc


class NeedsClaim(Exception):
    pass


def defer(*_):
    raise NeedsClaim()


def ingest(c, a, rid, ts, message):
    if site_file is None or not site_file.exists():
        return worker.process(c, a, rid, ts, message)
    try:
        # Validate locally first. Roll back before any network call, including
        # the messages insert. The durable queue precedes the sync checkpoint.
        worker.process(c, a, rid, ts, message, defer)
    except NeedsClaim:
        c.execute("INSERT OR IGNORE INTO reply_queue VALUES(?,?,?,?)",
                  (a["id"], rid, ts, providers.seal(message.as_string())))


def drain(c, a):
    aid = a["id"]
    c.execute("DELETE FROM reply_queue WHERE aid=? AND received<?", (aid, time.time()-86400))
    rows = c.execute("SELECT rid,received FROM reply_queue WHERE aid=? ORDER BY received LIMIT 100",
                     (aid,)).fetchall()
    for row in rows:
        rid, ts = row["rid"], row["received"]
        data = c.execute("SELECT headers FROM reply_queue WHERE aid=? AND rid=?", (aid, rid)).fetchone()
        if not data:
            continue
        message = email.message_from_string(providers.reveal(data["headers"]), policy=policy.default)
        try:
            worker.process(c, a, rid, ts, message, defer)
        except NeedsClaim:
            key = app.fingerprint(str(message.get("Message-ID", "")).strip())
            sender = parseaddr(str(message.get("From", "")))[1].lower()[:254]
            granted = claim_reply(a["email"], key, app.fingerprint(sender))
            worker.process(c, a, rid, ts, message, lambda *_: granted)
        c.execute("DELETE FROM reply_queue WHERE aid=? AND rid=?", (aid, rid))


def sync(aid):
    with request.store() as c:
        a = c.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
        if not a:
            return
        try:
            try:
                worker.collect(c, a, providers.headers, ingest)
            finally:
                drain(c, a)
            status = "正常"
        except CoordinationError:
            status = "防重复校验待重试，请检查服务器版本和登录"
        except Exception as exc:
            status = worker.failure(exc)
        c.execute(
            "UPDATE accounts SET checked=?,status=? WHERE id=?",
            (time.time(), status, aid),
        )


def due_accounts():
    with request.store() as c:
        return [
            a["id"] for a in c.execute(
                "SELECT id FROM accounts WHERE checked + CASE WHEN status IN "
                "('同步异常，请检查授权','服务商限流，稍后重试') THEN 600 ELSE 60 END < ? ORDER BY checked",
                (time.time(),),
            )
        ]


def poll():
    worker.schedule(due_accounts, sync, wake)


def dispatch(path, d):
    if path == "state":
        return dict(app.state(request), owner="本地独立模式", ms=True,
                    coordinated=bool(site_file and site_file.exists()))
    if path == "bind":
        return bind(d)
    parts = path.split("/")
    i = int(parts[0])
    if len(parts) == 3 and parts[1] == "remove":
        return app.remove(i, int(parts[2]), request)
    if len(parts) != 2:
        raise Problem("不支持的操作")
    action = parts[1]
    if action == "sync":
        app.refresh(i, request)
        wake.set()
        return True
    if action == "unread":
        return app.unread_count(i, request)
    if action == "disconnect":
        return app.disconnect(i, request)
    model, fn = {
        "folder": (app.FolderRequest, app.browse),
        "seen": (app.FolderRequest, app.seen),
        "rule": (app.Rule, app.put),
        "preview": (app.Letter, app.preview),
        "send": (app.Letter, app.compose),
        "signature": (app.Signature, app.save_signature),
    }[action]
    value = fn(i, d=model.model_validate(d), req=request)
    if isinstance(value, app.Response):
        return base64.b64encode(value.body).decode()
    return value


def main(path):
    global hub, site_file
    site_file = path.with_name("site")
    os.umask(0o077)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    active = False
    for line in sys.stdin.buffer:
        try:
            obj = json.loads(line)
            if not active:
                if obj["path"] != "unlock":
                    raise Problem("请先解锁")
                data = obj["data"]
                if "cached" in data:
                    key = remembered_key(path, data["cached"])
                else:
                    key = unlock(path, data["password"], data["create"])
                hub = data.get("hub")
                initialize(path, key)
                active = True
                threading.Thread(target=poll, daemon=True).start()
                response = {"value": True}
                if data.get("remember"):
                    # The native host consumes this field. Never forward it to the webview.
                    response["unlockKey"] = key.decode("ascii")
                del data, obj, line, key
            elif obj["path"] == "_session":
                hub = obj["data"]
                response = {"value": True}
            else:
                response = {"value": dispatch(obj["path"], obj.get("data") or {})}
        except Problem as exc:
            response = {"error": str(exc)}
        except Exception as exc:
            if active and isinstance(exc, app.HTTPException):
                response = {"error": exc.detail, "status": exc.status_code}
            else:
                response = {"error": "操作失败，请核对参数、网络和邮箱授权"}
        sys.stdout.buffer.write(
            json.dumps(response, ensure_ascii=False).encode() + b"\n"
        )
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
