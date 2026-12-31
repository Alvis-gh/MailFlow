import base64
import threading
import socket
import sys
import time
from email.utils import parseaddr

import httpx

from richmail import format_message
from app import signature, db, identity, rules, rule_files, fingerprint
from engine import guard, match
from providers import COMPANIES, INDEPENDENT, DOMAIN, headers, reveal, send


def sieve(a):
    # ManageSieve is bound only to loopback on this host.
    with socket.create_connection(("127.0.0.1", 4190), timeout=5) as sock:
        f = sock.makefile("rb")

        def response():
            active = False
            for line in f:
                if line.startswith(b"OK"):
                    return active
                if line.startswith((b"NO", b"BYE")):
                    break
                if line.strip().endswith(b" ACTIVE"):
                    active = True
            raise ValueError("sieve")

        response()
        auth = base64.b64encode(
            ("\0" + a["email"] + "\0" + reveal(a["secret"])).encode()
        )
        sock.sendall(b'AUTHENTICATE "PLAIN" "' + auth + b'"\r\n')
        response()
        sock.sendall(b"LISTSCRIPTS\r\n")
        return response()


def process(c, a, rid, ts, m, claim=None):
    i = a["id"]
    now = time.time()
    sender = parseaddr(str(m.get("From", "")))[1].lower()[:254]
    sender = sender.replace("\x00", " ")
    sender_domain = sender.rsplit("@", 1)[-1]
    subject = " ".join(str(m.get("Subject", "")).replace("\x00", " ").split())[:400]
    with c.transaction():
        if not c.execute(
            "select id from accounts where id=%s for update", (i,)
        ).fetchone():
            return
        if not c.execute(
            "insert into messages(aid,remoteid,sender,subject,received) values(%s,%s,%s,%s,%s) on conflict do nothing",
            (i, rid, sender, subject, ts),
        ).rowcount:
            return
        if ts < a["created"] or ts < now - 86400 or ts > now + 300:
            return
        r = match(
            [x for x in rules(c, i) if x["changed"] <= ts and x["start"] <= ts],
            sender,
            subject,
            now,
        )
        if not r:
            return
        mid = str(m.get("Message-ID", "")).strip()
        reason = guard(
            m,
            a["email"],
            outlook=a["kind"] == "outlook",
            corporate_domain=sender_domain if sender_domain in COMPANIES else DOMAIN,
        )
        if not reason and a["kind"] == "corp" and sieve(a):
            reason = "原网页邮箱规则已启用"
        counts = c.execute(
            "select count(*) n,count(*) filter(where sender in (%s,%s)) repeat from events where aid=%s and reserved and ts>%s",
            (sender, "local:" + fingerprint(sender), i, now - 86400),
        ).fetchone()
        if not reason and counts["repeat"]:
            reason = "同一发件人 24 小时内已处理"
        if not reason and counts["n"] >= 50:
            reason = "已达 24 小时 50 封上限"
        key = fingerprint(mid or rid)
        if not reason and claim and not claim(a["email"], key, fingerprint(sender)):
            reason = "另一模式已预留或达到共享限频"
        event = c.execute(
            "insert into events(aid,mid,sender,name,result,ts,reserved) values(%s,%s,%s,%s,%s,%s,%s) on conflict do nothing returning id",
            (
                i,
                key,
                sender,
                r["name"],
                "跳过 · " + reason if reason else "发送中或待核实",
                now,
                not reason,
            ),
        ).fetchone()
    if not event or reason:
        return
    # Reserve before SMTP. Never retry after an ambiguous SMTP response.
    try:
        files = rule_files(c, i, r["id"], r["changed"]) if r.get("files") else []
        body, html = format_message(r["body"], r.get("html", ""),
                                    signature(c, i) if r.get("useSignature") else "")
        send(a, c, sender, "Re: " + subject[:180], body, mid, files=files, **({"html": html} if html else {}))
        status = "已提交"
    except httpx.HTTPStatusError as exc:
        status = "发送未确认，请检查原邮箱"
        if a["kind"] == "outlook" and exc.response.status_code == 403:
            try:
                code = exc.response.json()["error"]["code"]
            except (ValueError, KeyError, TypeError):
                code = None
            if code == "ErrorAccountSuspend":
                status = "发送失败 · 微软限制发信，请登录 Outlook 网页版检查账号"
    except Exception:
        status = "发送未确认，请检查原邮箱"
    c.execute("update events set result=%s where id=%s", (status, event["id"]))


def collect(c, a, source, handle=process):
    i = a["id"]
    for rid, ts, m in source(a, c):
        handle(c, a, rid, ts, m)
        if a["kind"] != "outlook":
            c.execute("update accounts set cursorval=%s where id=%s", (rid, i))
    c.execute(
        "delete from messages where aid=%s and id not in (select id from messages where aid=%s order by received desc,id desc limit 300)",
        (i, i),
    )
    c.execute("delete from events where aid=%s and ts<%s", (i, time.time() - 30 * 86400))


def sync(i):
    with db() as c:
        if not c.execute("select pg_try_advisory_lock(%s) ok", (i,)).fetchone()["ok"]:
            return
        a = c.execute("select * from accounts where id=%s", (i,)).fetchone()
        if not a:
            return
        try:
            if identity(a["owner"].split("|")[0]) != a["owner"]:
                raise PermissionError()
            collect(c, a, headers)
            status = "正常"
        except Exception as e:
            print("sync", i, type(e).__name__, flush=True)
            status = failure(e)
        c.execute(
            "update accounts set checked=%s,status=%s where id=%s",
            (time.time(), status, i),
        )


def due_accounts():
    with db() as c:
        active = (
            " and exists (select 1 from hub_users h where h.enabled "
            "and accounts.owner=h.username || '|' || h.id::text)"
            if INDEPENDENT else ""
        )
        return [
            r["id"]
            for r in c.execute(
                "select id from accounts where checked+case when status in ('正常','同步异常，稍后重试') then 60 else 600 end < %s"
                + active + " order by checked",
                (time.time(),),
            )
        ]


def failure(exc):
    if isinstance(exc, PermissionError):
        return "同步异常，请检查授权"
    if isinstance(exc, httpx.HTTPStatusError):
        if exc.response.status_code in (401, 403):
            return "同步异常，请检查授权"
        if exc.response.status_code == 429:
            return "服务商限流，稍后重试"
    return "同步异常，稍后重试"


def schedule(due, run, wake):
    # At most one job per mailbox. Never wait for an entire batch to finish.
    pending = {}

    def task(i):
        try:
            run(i)
        except Exception as exc:
            print("mailbox task failed", i, type(exc).__name__, file=sys.stderr, flush=True)

    while True:
        wake.clear()
        pending = {i: t for i, t in pending.items() if t.is_alive()}
        try:
            if len(pending) < 4:
                for i in due():
                    if i not in pending:
                        # Local workers must not hold the process open after lock.
                        t = threading.Thread(target=task, args=(i,), daemon=True)
                        t.start()
                        pending[i] = t
                    if len(pending) == 4:
                        break
        except Exception as exc:
            print("mailbox scheduler", type(exc).__name__, file=sys.stderr, flush=True)
        wake.wait(4)


if __name__ == "__main__":
    schedule(due_accounts, sync, threading.Event())
