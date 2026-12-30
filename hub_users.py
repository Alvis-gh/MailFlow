"""Local administrator CLI for independent MailFlow accounts."""
import argparse
import getpass
import re
import secrets
import sys
from threading import BoundedSemaphore

import psycopg
from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

# Limit parallel memory use in the systemd service.
slots = BoundedSemaphore(2)


def username(value):
    name = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,63}", name):
        raise ValueError("用户名为 3 至 64 位英文字母、数字、点、下划线或短横线，以字母或数字开头")
    return name


def password_hash(password):
    if not 12 <= len(password) <= 256 or not password.strip():
        raise ValueError("密码长度须为 12 至 256 个字符，不能全为空格")
    return Argon2id(salt=secrets.token_bytes(16), length=32, iterations=3,
                    lanes=1, memory_cost=32768).derive_phc_encoded(password.encode())


def verify(password, encoded):
    with slots:
        if not encoded:
            # Do equivalent work for unknown or disabled accounts.
            password_hash("unknown-account")
            return False
        try:
            Argon2id.verify_phc_encoded(password.encode(), encoded)
        except InvalidKey:
            return False
        return True


def manage(conn, action, name, password=None):
    name = username(name)
    with conn.transaction():
        if action == "create":
            conn.execute("insert into hub_users(username,password_hash) values (%s,%s)",
                         (name, password_hash(password)))
            return
        row = conn.execute("select id from hub_users where username=%s for update",
                           (name,)).fetchone()
        if not row:
            raise ValueError("账号不存在")
        if action == "passwd":
            conn.execute("update hub_users set password_hash=%s where username=%s",
                         (password_hash(password), name))
        elif action in ("disable", "enable"):
            conn.execute("update hub_users set enabled=%s where username=%s",
                         (action == "enable", name))
        else:
            raise ValueError("未知操作")
        conn.execute("delete from sessions where owner=%s", (f"{name}|{row[0]}",))
        conn.execute("delete from attempts where email=%s", (name,))


def main():
    parser = argparse.ArgumentParser(description="管理 MailFlow 独立账号")
    parser.add_argument("action", choices=["create", "passwd", "disable", "enable", "list"])
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    with psycopg.connect("dbname=mailhub") as conn:
        if args.action == "list":
            for name, enabled in conn.execute("select username,enabled from hub_users order by username"):
                print(name, "已启用" if enabled else "已停用")
            return
        if not args.name:
            parser.error("请提供用户名")
        password = None
        if args.action in ("create", "passwd"):
            if not sys.stdin.isatty():
                parser.error("请从交互式终端输入密码")
            password = getpass.getpass("新密码（12 至 256 个字符）: ")
            if password != getpass.getpass("再次输入: "):
                parser.error("两次输入不一致")
        manage(conn, args.action, args.name, password)
    print("已完成", args.action, username(args.name))


if __name__ == "__main__":
    try:
        main()
    except psycopg.errors.UniqueViolation:
        sys.exit("账号已存在")
    except ValueError as exc:
        sys.exit(str(exc))
