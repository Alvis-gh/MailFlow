import re
import time
from email.utils import getaddresses

ADDR = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+")


def address(v):
    return bool(len(v) <= 254 and ADDR.fullmatch(v))


def match(rules, sender, subject, now=None):
    now = time.time() if now is None else now
    for r in sorted(rules, key=lambda x: (x["priority"], x["id"])):
        if not r["enabled"] or now < r["start"]:
            continue
        if r["end"] is not None and now >= r["end"]:
            continue
        if r["target"] not in (sender, "@" + sender.rsplit("@", 1)[-1]):
            continue
        if r["keyword"].casefold() in subject.casefold():
            return r


def _direct_brevo(m, sender, recipient, domain):
    # Only accept the receiving Outlook service's unambiguous authentication verdict.
    if not domain or not sender.endswith("@" + domain) or not address(recipient):
        return False
    if [a.lower() for _, a in getaddresses(m.get_all("To", []))] != [recipient]:
        return False
    if any(
        k in m
        for k in (
            "Cc",
            "Bcc",
            "List-Help",
            "List-Post",
            "List-Subscribe",
            "List-Owner",
            "List-Archive",
            "X-Campaign-ID",
            "X-Mailin-Campaign",
        )
    ):
        return False
    if not all(k in m for k in ("List-Unsubscribe", "X-Mailin-EID", "X-Sib-ID")):
        return False
    results = m.get_all("Authentication-Results", [])
    if len(results) != 1:
        return False
    host, *checks = str(results[0]).lower().split(";")
    if not re.fullmatch(r"mx\.microsoft\.com(?:\s+\d+)?", host.strip()):
        return False

    def passed(method, field, expected):
        pattern = rf"^\s*{method}=pass(?=\s).*?\s{field}={expected}(?:\s|$)"
        return any(re.search(pattern, check, re.DOTALL) for check in checks)

    return (
        passed("spf", r"smtp\.mailfrom", r"(?:[a-z0-9-]+\.)+sender-sib\.com")
        and passed("dkim", r"header\.d", re.escape(domain))
        and passed("dmarc", r"header\.from", re.escape(domain))
    )


def guard(m, own, *, outlook_recipient="", corporate_domain="", target=""):
    senders = getaddresses(m.get_all("From", []))
    if len(senders) != 1:
        return "发件人不唯一"
    sender = senders[0][1].lower()
    direct = _direct_brevo(m, sender, outlook_recipient, corporate_domain)
    if (
        not address(sender)
        or sender == outlook_recipient
        or (sender in own and not (direct and target == sender))
    ):
        return "本人或地址无效"
    if not re.fullmatch(r"<[^<>\s]{1,500}>", str(m.get("Message-ID", "")).strip()):
        return "无有效邮件标识"
    if re.search(
        r"no[-_.]?reply|mailer-daemon|postmaster|bounce|do[-_.]?not[-_.]?reply",
        sender.split("@")[0],
    ):
        return "系统发件人"
    if (
        not direct and ("List-Unsubscribe" in m or "List-Unsubscribe-Post" in m)
    ) or any(
        k in m
        for k in [
            "List-ID",
            "X-Auto-Response-Suppress",
            "X-Autoreply",
            "X-Autorespond",
            "Resent-From",
        ]
    ):
        return "列表或自动邮件"
    if m.get("Auto-Submitted", "no").lower() != "no" or m.get(
        "Precedence", ""
    ).lower() in ("bulk", "list", "junk", "auto_reply"):
        return "自动或群发邮件"
    if (
        m.get("Return-Path", "").strip() == "<>"
        or m.get_content_type() == "multipart/report"
    ):
        return "退信"
    if re.match(
        r"^\s*(auto(matic)?[ -]?(reply|response)|out of office|自动回复|自动答复)",
        str(m.get("Subject", "")),
        re.IGNORECASE,
    ):
        return "自动回复主题"
    if m.get("Reply-To") and [
        a.lower() for _, a in getaddresses(m.get_all("Reply-To"))
    ] != [sender]:
        return "回复地址不一致"
    if re.search(
        r"\b(dmarc|spf|dkim)=fail\b",
        " ".join(m.get_all("Authentication-Results", [])),
        re.IGNORECASE,
    ):
        return "发件认证失败"
    return ""
