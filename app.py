import mailfiles
import richmail
from providers import ConsentRequired, PartialDelivery
import hub_users
from urllib.parse import quote
import hashlib
import json
import re
import secrets
import time

import msal
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from psycopg import connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from engine import address, match
from providers import (
    COMPANIES,
    custom_secret,
    INDEPENDENT,
    DOMAIN,
    HOST,
    READY,
    WRITE_SCOPES,
    graph,
    inbox,
    microsoft,
    read,
    reveal,
    seal,
    send,
)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class LocalRequest:
    """Only constructed in the desktop subprocess, never from HTTP fields."""
    def __init__(self, store):
        self.store = store


def db(req=None):
    if isinstance(req, LocalRequest):
        return req.store()
    return connect("dbname=mailhub", row_factory=dict_row, autocommit=True, connect_timeout=10)


def err(msg="参数不正确", code=400):
    raise HTTPException(code, msg)


@app.exception_handler(RequestValidationError)
async def invalid(req, e):
    return JSONResponse({"detail": "请检查输入的格式和长度"}, 422)


@app.middleware("http")
async def secure(req, call):
    if req.method != "GET" and (
        req.headers.get("origin") != HOST or req.headers.get("x-hub") != "1"
    ):
        return JSONResponse({}, 403)
    return await call(req)


def sid(req):
    return hashlib.sha256(req.cookies.get("__Host-hub", "").encode()).hexdigest()


def identity(email):
    if INDEPENDENT:
        with db() as c:
            row = c.execute("select id from hub_users where username=%s and enabled",
                            (email,)).fetchone()
            return f"{email}|{row['id']}" if row else None
    with connect("dbname=pfa", connect_timeout=10) as p:
        r = p.execute(
            "select generation from hub_identity where username=%s", (email,)
        ).fetchone()
        return email + "|" + r[0] if r else None


# Independent accounts revoke sessions transactionally on reset/disable.
# Legacy mail authentication cannot observe external password changes immediately.
DAY = 86400
SESSION_TTL = 400 * DAY if INDEPENDENT else 12 * 3600


def set_session_cookie(res, token):
    res.set_cookie(
        "__Host-hub", token, secure=True, httponly=True, samesite="lax",
        max_age=None if token.startswith("session.") else SESSION_TTL, path="/",
    )


def user(c, req, res=None):
    if isinstance(req, LocalRequest):
        return "local"
    now = time.time()
    s = c.execute(
        "select owner,expires from sessions where sid=%s and expires>%s",
        (sid(req), now),
    ).fetchone()
    if not s or identity(s["owner"].split("|")[0]) != s["owner"]:
        err("请重新登录", 401)
    # The state endpoint runs on startup and periodically while the app is open.
    # Never recreate a session removed by logout, password reset or disable.
    if INDEPENDENT and res is not None and s["expires"] <= now + SESSION_TTL - DAY:
        if c.execute(
            "update sessions set expires=%s where sid=%s and owner=%s and expires=%s and expires>%s",
            (now + SESSION_TTL, sid(req), s["owner"], s["expires"], now),
        ).rowcount:
            set_session_cookie(res, req.cookies["__Host-hub"])
    return s["owner"]


def account(c, u, i):
    a = c.execute("select * from accounts where owner=%s and id=%s", (u, i)).fetchone()
    if not a:
        err("找不到邮箱", 404)
    return a


def save(c, u, email, kind, secret):
    row = c.execute(
        """insert into accounts(owner,email,kind,secret) values(%s,%s,%s,%s)
    on conflict(email) do update set secret=excluded.secret, checked=0,status='等待同步'
    where accounts.owner=excluded.owner and accounts.kind=excluded.kind returning id""",
        (u, email, kind, secret),
    ).fetchone()
    if not row:
        err("此邮箱已有绑定，请先解除原绑定", 409)


class Auth(BaseModel):
    remember: bool = True
    provider: str | None = None
    imap: str = Field(default="", max_length=253)
    smtp: str = Field(default="", max_length=253)
    port: int = 465
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=256)


def issue_session(c, req, res, u, remember=True):
    # The prefix is covered by the session digest, including on renewal.
    token = ("" if remember else "session.") + secrets.token_urlsafe(40)
    c.execute(
        "delete from sessions where sid=%s or expires<=%s",
        (sid(req), time.time()),
    )
    c.execute(
        "insert into sessions values(%s,%s,%s,null)",
        (
            hashlib.sha256(token.encode()).hexdigest(),
            u,
            time.time() + SESSION_TTL,
        ),
    )
    set_session_cookie(res, token)


def record_attempt(c, name):
    with c.transaction():
        c.execute("select pg_advisory_xact_lock(1,hashtext(%s))", (name,))
        now = time.time()
        c.execute("delete from attempts where ts < %s", (now - 300,))
        if c.execute("select count(*) n from attempts where email=%s",
                     (name,)).fetchone()["n"] >= 8:
            err("请五分钟后重试", 429)
        c.execute("insert into attempts values(%s,%s)", (name, now))


@app.get("/api/auth-mode")
def auth_mode():
    return {"accounts": INDEPENDENT}


def independent_login(req, res, d):
    try:
        name = hub_users.username(d.email)
    except ValueError:
        err("账号或密码错误")
    with db() as c:
        record_attempt(c, name)
        row = c.execute("select id,password_hash from hub_users where username=%s and enabled",
                        (name,)).fetchone()
        if not hub_users.verify(d.password, row and row["password_hash"]):
            err("账号或密码错误")
        with c.transaction():
            # A concurrent reset or disable must invalidate this login too.
            if not c.execute("select 1 from hub_users where id=%s and enabled and password_hash=%s for share",
                             (row["id"], row["password_hash"])).fetchone():
                err("账号或密码错误")
            c.execute("delete from attempts where email=%s", (name,))
            issue_session(c, req, res, f"{name}|{row['id']}", d.remember)
    return True


@app.post("/api/login")
@app.post("/api/bind")
def auth(req: Request, res: Response, d: Auth):
    login = req.url.path.endswith("/login")
    if login and INDEPENDENT:
        return independent_login(req, res, d)
    e = d.email.strip().lower()
    failure = "登录失败，请检查密码、授权码和 IMAP/SMTP 服务" if login else "连接失败，请检查邮箱地址、密码或授权码及收发服务设置"
    if not address(e) or re.search(r"[\r\n\0]", d.password):
        err(failure)
    with db() as c:
        u = None if login else user(c, req)
        domain = e.rsplit("@", 1)[1]
        if login:
            if domain != DOMAIN:
                err(failure)
            kind = "corp"
            u = identity(e)
        elif INDEPENDENT and d.provider == "imap":
            kind = "imap"
        else:
            kind = "company" if domain in COMPANIES else {"qq.com": "qq", "163.com": "163"}.get(domain)
            if not kind or (d.provider is not None and d.provider != kind):
                err(failure)
        if not u:
            err(failure)
        if login:
            record_attempt(c, e)
        if kind == "imap":
            try:
                secret = custom_secret(e, d.password, d.imap, d.smtp, d.port)
            except ValueError as exc:
                err(str(exc))
        else:
            secret = seal(d.password)
        a = dict(kind=kind, email=e, secret=secret)
        try:
            with inbox(a):
                pass
            if not login:
                send(a, c)
        except Exception:
            err(failure)
        with c.transaction():
            if login:
                c.execute("delete from attempts where email=%s", (e,))
                previous = c.execute(
                    "select secret from accounts where email=%s and owner=%s", (e, u)
                ).fetchone()
                if previous and reveal(previous["secret"]) != d.password:
                    c.execute("delete from sessions where owner=%s", (u,))
            save(c, u, e, kind, a["secret"])
            if login:
                issue_session(c, req, res, u, d.remember)
    return True


@app.post("/api/logout")
def logout(req: Request, res: Response):
    with db() as c:
        c.execute("delete from sessions where sid=%s", (sid(req),))
    res.delete_cookie("__Host-hub", secure=True, httponly=True)
    return True


@app.post("/api/microsoft")
def begin(req: Request, reconnect: int = 0):
    with db() as c:
        u = user(c, req)
        options = {"prompt": "select_account"}
        if reconnect:
            a = account(c, u, reconnect)
            if a["kind"] != "outlook":
                err()
        if not READY:
            err("管理员尚未配置微软应用")
        flow = microsoft(msal.SerializableTokenCache()).initiate_auth_code_flow(
            WRITE_SCOPES, redirect_uri=HOST + "/api/callback", **options
        )
        if reconnect:
            flow["reconnect"] = reconnect
        c.execute(
            "update sessions set flow=%s where sid=%s",
            (seal(json.dumps(flow)), sid(req)),
        )
        return flow["auth_uri"]


@app.get("/api/callback")
def callback(req: Request):
    with db() as c:
        u = user(c, req)
        try:
            with c.transaction():
                row = c.execute(
                    "select flow from sessions where sid=%s for update", (sid(req),)
                ).fetchone()
                flow = json.loads(reveal(row["flow"]))
                if req.query_params.get("state") != flow["state"]:
                    err()
                c.execute("update sessions set flow=null where sid=%s", (sid(req),))
            reconnect = flow.pop("reconnect", 0)
            cache = msal.SerializableTokenCache()
            result = microsoft(cache).acquire_token_by_auth_code_flow(
                flow, dict(req.query_params)
            )
            if "access_token" not in result:
                # Only return allowlisted reasons and numeric provider codes.
                reason = result.get("error")
                if reason not in ("access_denied", "invalid_grant", "invalid_scope", "invalid_client"):
                    reason = "denied"
                code = re.search(r"ADSTS([0-9]{4,10})", result.get("error_description", ""))
                suffix = "&code=" + code[1] if code else ""
                return RedirectResponse("/?auth=" + reason + suffix)
            if "mail.readwrite" not in result.get("scope","").lower():
                return RedirectResponse("/?auth=missing")
            e = graph(result["access_token"], "?$select=mail")["mail"].lower()
            if not address(e) or e.endswith("@" + DOMAIN):
                err()
            if reconnect and account(c, u, reconnect)["email"].lower() != e:
                return RedirectResponse("/?auth=mismatch")
            save(c, u, e, "outlook", seal(cache.serialize()))
        except Exception:
            return RedirectResponse("/?auth=error")
        return RedirectResponse("/?auth=ok")


def rules(c, i):
    return [
        dict(**r["data"], id=r["id"], changed=r["changed"])
        for r in c.execute("select id,aid,data,changed from rules where aid=%s order by id", (i,))
    ]


@app.get("/api/state")
def state(req: Request, res: Response = None):
    with db(req) as c:
        u = user(c, req, res)
        boxes = c.execute(
            "select id,email,kind,status,checked from accounts where owner=%s order by id",
            (u,),
        ).fetchall()
        for a in boxes:
            a["rules"] = rules(c, a["id"])
            a["signature"] = signature(c, a["id"])

        def recent(table, fields, sort):
            return c.execute(
                f"select {fields} from {table} t join accounts a on t.aid=a.id where a.owner=%s order by {sort} desc limit 150",
                (u,),
            ).fetchall()

        events = recent("events", "t.id,aid,sender,name,result,ts", "ts")
        for event in events:
            if (event["sender"] or "").startswith("local:"):
                event["sender"] = "本机已隐藏地址"
        return dict(
            owner=u.split("|")[0],
            customImapEnabled=INDEPENDENT,
            companyEnabled=bool(COMPANIES),
            accounts=boxes,
            ms=READY,
            messages=recent("messages", "t.id,aid,sender,subject,received", "received"),
            events=events,
        )


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


class ReplyClaim(BaseModel):
    mid: str = Field(pattern=r"^[a-f0-9]{64}$")
    sender: str = Field(pattern=r"^[a-f0-9]{64}$")
    mailbox: str = Field(pattern=r"^[a-f0-9]{64}$")


@app.get("/api/reply-boxes")
def reply_boxes(req: Request, res: Response):
    res.headers["Cache-Control"] = "no-store"
    with db() as c:
        return {"boxes": {fingerprint(row["email"].lower()): row["id"] for row in c.execute(
            "select id,email from accounts where owner=%s", (user(c, req),)
        )}}


def reserve_local(c, owner, i, d):
    # Same account lock and unique (aid,mid) as the server worker. Never grant
    # a second attempt if the first HTTP response or SMTP acknowledgement is lost.
    with c.transaction():
        row = c.execute("select email from accounts where id=%s and owner=%s for update",
                        (i, owner)).fetchone()
        if not row or fingerprint(row["email"].lower()) != d.mailbox:
            err("邮箱绑定已变更", 409)
        now = time.time()
        recent = c.execute(
            "select sender from events where aid=%s and reserved and ts>%s",
            (i, now - DAY),
        ).fetchall()
        if len(recent) >= 50 or any(
            e["sender"] == "local:" + d.sender or fingerprint(e["sender"]) == d.sender
            for e in recent
        ):
            return {"granted": False}
        event = c.execute(
            "insert into events(aid,mid,sender,name,result,ts,reserved) "
            "values(%s,%s,%s,%s,%s,%s,true) on conflict do nothing returning id",
            (i, d.mid, "local:" + d.sender, "本地自动回复", "本地已预留，发送结果请查看本机", now),
        ).fetchone()
        return {"granted": bool(event)}


@app.post("/api/{i}/reply-claim")
def reply_claim(i: int, d: ReplyClaim, req: Request):
    with db() as c:
        return reserve_local(c, user(c, req), i, d)


@app.post("/api/{i}/disconnect")
def disconnect(i: int, req: Request):
    with db(req) as c:
        u = user(c, req)
        if account(c, u, i)["kind"] == "corp":
            err("主账号不可解绑")
        c.execute("delete from accounts where owner=%s and id=%s", (u, i))
    return True


def checked_files(entries, old=()):
    try:
        return mailfiles.validate(entries, old)
    except (ValueError, KeyError, TypeError, AttributeError):
        err("附件无效或过大，请重新选择。最多 10 个非空文件，合计不超过 20 MiB")


def rule_files(c, aid, rid, changed=None):
    row = c.execute("select file_blob,changed from rules where aid=%s and id=%s",
                    (aid, rid)).fetchone()
    if not row or (changed is not None and row["changed"] != changed):
        err("规则已变更，请刷新")
    return json.loads(reveal(row["file_blob"])) if row["file_blob"] else []


def signature(c, aid):
    row = c.execute("select content from signatures where aid=%s", (aid,)).fetchone()
    return reveal(row["content"]) if row else ""


class Signature(BaseModel):
    html: str = Field(max_length=16000)


@app.post("/api/{i}/signature")
def save_signature(i: int, d: Signature, req: Request):
    with db(req) as c:
        account(c, user(c, req), i)
        html = richmail.clean(d.html)
        if len(richmail.plain(html)) > 3000:
            err("签名过长，请缩短到 3000 字以内")
        if richmail.plain(html):
            c.execute("""insert into signatures(aid,content) values(%s,%s)
                         on conflict(aid) do update set content=excluded.content""", (i, seal(html)))
        else:
            c.execute("delete from signatures where aid=%s", (i,))
    return True


class Rule(BaseModel):
    html: str = Field(default="", max_length=50000)
    useSignature: bool = False
    files: list[dict] | None = Field(default=None, max_length=10)
    id: int = 0
    name: str = Field(min_length=1, max_length=60)
    target: str = Field(max_length=254)
    keyword: str = Field(max_length=100, default="")
    body: str = Field(min_length=1, max_length=5000)
    priority: int = Field(ge=1, le=999)
    enabled: bool = False
    start: int = 0
    end: int | None = None


@app.post("/api/{i}/rule")
def put(i: int, d: Rule, req: Request):
    with db(req) as c:
        a = account(c, user(c, req), i)
        t = d.target.strip().lower()
        if (
            not address("a" + t if t.startswith("@") else t)
            or not d.body.strip()
            or not d.name.strip()
            or (d.end is not None and d.start >= d.end)
        ):
            err("检查地址、回复内容或生效时间")
        if t == a["email"]:
            err("不能回复自己")
        d.html = richmail.clean(d.html)
        d.target = t
        d.keyword = d.keyword.strip()
        old = rule_files(c,i,d.id) if d.id else []
        files = checked_files(d.files, old) if d.files is not None else old
        data = Jsonb(dict(d.model_dump(exclude={"id","files"}), files=mailfiles.metadata(files)))
        blob = seal(json.dumps(files)) if files else None
        if d.id:
            if not c.execute(
                "update rules set data=%s,file_blob=%s,changed=%s where id=%s and aid=%s",
                (data, blob, time.time(), d.id, i),
            ).rowcount:
                err()
        else:
            if len(rules(c, i)) >= 50:
                err("每个邮箱最多 50 条规则")
            c.execute(
                "insert into rules(aid,data,file_blob,changed) values(%s,%s,%s,%s)",
                (i, data, blob, time.time()),
            )
    return True


@app.post("/api/{i}/remove/{rid}")
def remove(i: int, rid: int, req: Request):
    with db(req) as c:
        account(c, user(c, req), i)
        c.execute("delete from rules where aid=%s and id=%s", (i, rid))
    return True


class Letter(BaseModel):
    files: list[dict] = Field(default_factory=list, max_length=10)
    to: str = Field(max_length=13000)
    cc: str = Field(default="", max_length=13000)
    bcc: str = Field(default="", max_length=13000)
    html: str = Field(default="", max_length=200000)
    quote: str = Field(default="", max_length=151000)
    useSignature: bool = False
    subject: str = Field(max_length=300)
    body: str = Field(default="", max_length=30000)


@app.post("/api/{i}/preview")
def preview(i: int, req: Request, d: Letter):
    with db(req) as c:
        account(c, user(c, req), i)
        if not address(d.to.lower()):
            err("请输入完整发件地址")
        return match(rules(c, i), d.to.lower(), d.subject)


@app.post("/api/{i}/send")
def compose(i: int, req: Request, d: Letter):
    with db(req) as c:
        a = account(c, user(c, req), i)
        try:
            to, cc, bcc = richmail.recipients(d.to, d.cc, d.bcc)
        except ValueError:
            err("请检查收件、抄送和密送地址，合计最多 50 人，至少填写一位收件人")
        if re.search("[\r\n]", d.subject) or not (d.body.strip() or d.files or d.quote):
            err("请检查主题并填写正文或添加附件")
        body, html = richmail.format_message(d.body, d.html,
            signature(c, i) if d.useSignature else "", d.quote)
        files = checked_files(d.files)
        try:
            send(a, c, to, d.subject, body, files=files, html=html, cc=cc, bcc=bcc)
        except ConsentRequired:
            err("请到我的邮箱重新授权 Outlook 后再发送大附件")
        except PartialDelivery:
            err("部分地址被拒收，其余已提交。请先确认收件情况，避免重复发送")
        except Exception:
            err("未确认发送结果，请先检查原邮箱，避免重复发送")
    return True


@app.get("/api/{i}/read/{key}")
def detail(i: int, key: int, req: Request):
    with db(req) as c:
        a = account(c, user(c, req), i)
        row = c.execute(
            "select remoteid from messages where aid=%s and id=%s", (i, key)
        ).fetchone()
        if not row:
            err()
        try:
            return read(a, c, row["remoteid"])
        except Exception:
            err("无法读取，请检查原邮箱或重新授权")


@app.post("/api/{i}/sync")
def refresh(i: int, req: Request):
    with db(req) as c:
        account(c, user(c, req), i)
        c.execute("update accounts set checked=0,status='等待同步' where id=%s", (i,))
    return True


class FolderRequest(BaseModel):
    detail: bool = False
    attachment: str | None = Field(default=None, max_length=1024)
    folder: str = Field(max_length=20)
    page: int = Field(default=0, ge=0, le=3000)
    key: str = Field(default="", max_length=1024)


@app.post("/api/{i}/folder")
def browse(i: int, d: FolderRequest, req: Request):
    from providers import FOLDERS, folder_page

    if d.folder not in FOLDERS:
        err()
    with db(req) as c:
        a = account(c, user(c, req), i)
        try:
            if not d.key:
                return folder_page(a, c, d.folder, d.page)
            import re

            pattern = r"[a-zA-Z0-9_+=/-]+" if a["kind"] == "outlook" else r"\d+:\d+"
            if re.fullmatch(pattern, d.key):
                if d.attachment is not None:
                    name, raw = read(a, c, d.key, d.folder, selected=d.attachment)
                    return Response(raw, media_type="application/octet-stream", headers={
                        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(name, safe=""),
                        "X-Content-Type-Options": "nosniff",
                        "Cache-Control": "no-store",
                    })
                return read(a, c, d.key, d.folder, detail=d.detail)
        except LookupError:
            err("该邮箱未提供此文件夹")
        except Exception:
            err("读取失败，请刷新或检查邮箱授权")
        err()


@app.post("/api/{i}/unread")
def unread_count(i: int, req: Request):
    from providers import inbox_unread

    with db(req) as c:
        a = account(c, user(c, req), i)
        try:
            return inbox_unread(a, c)
        except Exception:
            err("暂时无法读取未读数")


@app.post("/api/{i}/seen")
def seen(i: int, d: FolderRequest, req: Request):
    from providers import ConsentRequired, FOLDERS, mark_seen

    if d.folder not in FOLDERS:
        err()
    with db(req) as c:
        a = account(c, user(c, req), i)
        pattern = r"[a-zA-Z0-9_+=/-]+" if a["kind"] == "outlook" else r"[0-9]+:[1-9][0-9]*"
        if not re.fullmatch(pattern, d.key):
            err()
        try:
            mark_seen(a, c, d.folder, d.key)
        except ConsentRequired:
            err("请重新授权 Outlook 以同步已读状态", 409)
        except Exception:
            err("未能同步已读状态，请重试", 502)
    return True
