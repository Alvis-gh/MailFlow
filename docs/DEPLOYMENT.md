# MailFlow 服务端部署与账号管理

[首页](../README.md) · [直接在本机使用](DESKTOP.md#本地独立模式) · [连接已有站点](DESKTOP.md#服务器模式)

## 先确定部署方式

本指南以 **Ubuntu Server 24.04、单台主机、独立账号** 为例，使用 main 分支的服务器代码。1.1.0 桌面客户端可以连接新站点，但 v1.1.0 标签里的旧服务端没有独立账号功能。仅需个人本机收发时，安装桌面版即可，不必执行下列命令。

| 配置 | 登录方式 | 依赖 |
| --- | --- | --- |
| `HUB_AUTH=accounts`，新站点推荐 | 管理员创建用户名和密码，用户登录后逐个添加邮箱 | 本机 PostgreSQL 和已有邮箱服务商 |
| `HUB_AUTH=corporate`，未设置时的默认值 | 原有企业邮箱账号和密码 | 另需 PostfixAdmin 身份视图、Dovecot 与 ManageSieve，见[旧站点](#保留原有企业认证) |

**托管范围**　MailFlow 连接已开通的企业邮箱。后台进程轮询收件箱，执行自动回复，用户可通过网页或桌面端发信。原邮件仍由原服务商存储。接入域名无需更改 MX 记录，也不会自动开通员工邮箱。这里的独立账号由服务器管理员在终端维护，没有公开注册入口。

**旧站点请勿直接改登录模式。** 两种模式的用户标识不同，切换不会迁移邮箱、规则和历史记录，同一邮箱地址也不能绑定给两个账号。试用新模式请使用独立主机或隔离环境，避免两套规则重复发信。

## 1. 准备主机和域名

以下命令在同一 Bash 会话执行，使用有 sudo 权限的普通用户。从空白应用环境开始，已有站点不要重复执行初始化命令。请把所有示例域名替换成自己的实际域名。

| 示例 | 含义 |
| --- | --- |
| `hub.example.com` | 给用户访问的站点域名，DNS A 记录指向这台服务器。有 AAAA 记录时也应能通过 IPv6 到达 |
| `example.com`、`example.org` | 两家已有企业邮箱的地址后缀，不带 @ |
| `imap.example.com`、`smtp.example.com` | 邮箱服务商提供的主机名，可以与邮箱域名完全不同 |

对外开放 HTTPS 443。下方使用 HTTP 验证证书时还需要 80。保留受控的管理入口。应用 API 只监听 127.0.0.1:8766，PostgreSQL 经本机套接字访问。允许服务器出站连接 DNS、HTTPS、IMAP TLS 993 和所需的 SMTP 465 或 587。

```bash
SITE=hub.example.com
sudo apt update
sudo apt install -y git ca-certificates curl openssl nginx certbot python3 python3-venv postgresql
sudo systemctl enable --now postgresql nginx
/usr/bin/python3 --version
sudo -u postgres psql -Atc 'show server_version'
```

前端构建需 Node.js 22.12+ 和 npm，可按 [Node.js 安装说明](https://nodejs.org/en/download)安装，或在另一台装有 Node.js 的机器执行构建后把同一提交的 dist 目录复制回来。不要使用旧版系统 Node.js 强行构建。

```bash
node -v
npm -v
git clone --branch main https://github.com/Alvis-gh/MailFlow.git
cd MailFlow
git rev-parse HEAD
npm ci
npm run build
test -s dist/index.html
```

记下提交号以便回退。后续命令均从仓库根目录执行。

## 2. 创建系统用户和数据库

Linux 用户和 PostgreSQL 角色都叫 `mailhub`。它们只运行应用，与员工登录用的 MailFlow 用户分开。以下命令仅首次执行。

```bash
sudo useradd --system --user-group --no-create-home --home-dir /opt/nxl-hub --shell /usr/sbin/nologin mailhub
sudo -u postgres createuser --no-superuser --no-createdb --no-createrole mailhub
sudo -u postgres createdb --owner=mailhub mailhub
sudo -u mailhub psql -X -d mailhub -v ON_ERROR_STOP=1 < schema.sql
sudo -u mailhub psql -X -d mailhub -c 'SELECT current_user, current_database();'
sudo -u mailhub psql -X -d mailhub -c '\dt'
```

用户名和数据库名都应为 `mailhub`，应能看到 `hub_users`、`accounts`、`rules` 等表。应用按固定库名连接。若认证失败，请检查同名用户及本机 [peer 认证](https://www.postgresql.org/docs/current/auth-peer.html)规则，不要为此开放公网数据库或全局免密访问。

## 3. 安装应用文件和依赖

```bash
sudo install -d -m 755 /opt/nxl-hub /opt/nxl-hub/dist /opt/nxl-hub-env
sudo install -m 644 app.py hub_users.py providers.py worker.py engine.py mailfiles.py richmail.py /opt/nxl-hub/
sudo cp -R dist/. /opt/nxl-hub/dist/
sudo chmod -R a+rX /opt/nxl-hub/dist
sudo /usr/bin/python3 -m venv /opt/nxl-hub-env/build
sudo /opt/nxl-hub-env/build/bin/python -m pip install --target /opt/nxl-hub-env/libhub -r requirements.txt
sudo -u mailhub env PYTHONPATH=/opt/nxl-hub-env/libhub /usr/bin/python3 -c 'import fastapi,uvicorn,psycopg,msal,cryptography,httpx'
```

最后一条无错误即可。两个 systemd 服务都使用系统 Python 3.12 和同一份 libhub。桌面邮件引擎、Rust 和图形界面无需安装在服务器。

## 4. 设置站点与密钥

确认 `echo "$SITE"` 显示自己的域名。下列命令以独占方式创建配置，文件已存在会退出，防止误换密钥。不要把密钥写入命令行、Git 或工单。

```bash
sudo env SITE="$SITE" PYTHONPATH=/opt/nxl-hub-env/libhub /usr/bin/python3 - <<'PY'
import os
from cryptography.fernet import Fernet
os.umask(0o077)
with open("/etc/nxl-hub.env", "x") as f:
    print("HUB_AUTH=accounts", file=f)
    print("HUB_ORIGIN=https://" + os.environ["SITE"], file=f)
    print("HUB_KEY=" + Fernet.generate_key().decode(), file=f)
PY
sudo stat -c '%U %a %n' /etc/nxl-hub.env
```

应显示 `root 600`。站点地址必须与浏览器访问的 HTTPS 源完全一致，不能包含路径或尾斜线。单独加密备份环境文件。丢失 HUB_KEY 会影响已有邮箱凭据、授权信息和规则附件的解密，重装或升级时请保留原值。

## 配置企业域名

**默认可跳过本节。** 独立账号登录后选择「企业邮箱 / 自定义 IMAP」，每个邮箱独立填写服务商提供的收发主机，无需配置本机邮局、MAIL_HOST、MAIL_DOMAIN 或 HUB_DOMAINS。服务器仅允许自定义连接访问公网域名，收信使用 993 TLS，发信选择 465 TLS 或 587 STARTTLS。请在部署网络中限制服务进程访问内部服务及管理网段。

如果要提供「企业邮箱（管理员预设）」快捷入口，在 /etc/nxl-hub.env 中增加 `HUB_DOMAINS=/etc/mailflow/domains.json`，再按下方步骤创建文件。预设只用于该入口，不限制自定义邮箱。已有预设邮箱的站点请保留原配置。

```bash
sudo install -d -o root -g mailhub -m 750 /etc/mailflow
sudoedit /etc/mailflow/domains.json
```

每个域名一项。以下例子中，两个域名使用不同邮件服务商。

```json
{
  "example.com": {
    "imap": "imap.example.com",
    "smtp": "smtp.example.com",
    "port": 465
  },
  "example.org": {
    "imap": "mail.example.org",
    "smtp": "mail.example.org",
    "port": 587
  }
}
```

- 域名和主机名用小写，不加协议、路径或端口。子域名单独配置。域名列表仅保存在服务端。客户端只获知企业邮箱选项是否可用，提交完整邮箱地址后由服务端匹配。
- IMAP 固定使用 TLS 993。SMTP 的 465 使用 TLS，587 使用 STARTTLS。收发都用完整邮箱地址及同一密码或授权码。仅支持 OAuth 的微软账号请走下方 Outlook 授权。
- QQ 和网易 163 已内置，无需写入文件。只接个人邮箱时文件内容写 `{}`。此文件只写可信服务器地址，不放密码。变更地址前确认新主机归属，后续连接会向它提交邮箱凭据。
- 取消托管前先停用规则并处理解绑。删除域名配置不会清除历史数据，会让对应邮箱无法连接。

```bash
sudo chown root:mailhub /etc/mailflow/domains.json
sudo chmod 640 /etc/mailflow/domains.json
sudo -u mailhub /usr/bin/python3 -m json.tool /etc/mailflow/domains.json >/dev/null
```

服务安装后，每次修改配置都要重启 API 和后台进程。若无法连接，可从服务器用以下命令检查证书和端口，示例不发送登录凭据。

```bash
openssl s_client -brief -connect imap.example.com:993 -verify_hostname imap.example.com -verify_return_error </dev/null
openssl s_client -brief -connect smtp.example.com:465 -verify_hostname smtp.example.com -verify_return_error </dev/null
openssl s_client -brief -starttls smtp -connect mail.example.org:587 -verify_hostname mail.example.org -verify_return_error </dev/null
```

## 5. 创建用户并启动服务

下面的 Bash 函数只在当前终端有效。新开终端时先重新定义它。命令在终端隐藏输入密码，不接受把密码直接写在参数中。

```bash
mailflow_users() {
  sudo -u mailhub env PYTHONPATH=/opt/nxl-hub-env/libhub /usr/bin/python3 /opt/nxl-hub/hub_users.py "$@"
}
mailflow_users create alice
mailflow_users list
```

用户名为 3 至 64 位英文字母、数字、点、下划线或短横线，须以字母或数字开头，统一转为小写。密码为 12 至 256 个字符。每人分配一个账号，通过安全渠道交付。用户列表不会输出密码。

| 常用管理命令 | 效果 |
| --- | --- |
| `mailflow_users passwd alice` | 重置站点密码并使旧会话失效，保留邮箱绑定和规则 |
| `mailflow_users disable alice` | 禁止登录、清理会话并停止后续轮询。已发出的邮件无法撤回，进行中的任务可能完成 |
| `mailflow_users enable alice` | 恢复登录与后台处理，重新登录后可见原有数据。恢复前留意原有已启用规则 |

```bash
sudo install -m 644 mailhub.service mailhub-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mailhub.service mailhub-worker.service
sudo systemctl is-active mailhub mailhub-worker
curl -fsS http://127.0.0.1:8766/api/auth-mode
```

两行都应为 `active`，接口应返回 `{"accounts":true}`。如果进程刚启动，请稍等几秒再访问。mailhub 提供网页 API，mailhub-worker 在用户离线时仍轮询邮箱和处理自动回复。只启动前者会导致网页可用但后台不工作。

## 6. 配置 HTTPS 和 Nginx

已有证书可跳过申请步骤，将 nginx.conf 中两个证书路径替换为实际路径。新主机可在 Ubuntu 默认 Nginx 站点能通过公网 80 访问 `/var/www/html` 时，用 [Certbot](https://eff-certbot.readthedocs.io/en/stable/using.html#webroot) 申请。使用其他 Web 根目录或 DNS 验证时按实际环境调整。

```bash
sudo certbot certonly --webroot -w /var/www/html -d "$SITE"
sudo certbot certificates
```

确认证书文件名和路径与模板一致。模板必须在 Nginx 的 http 上下文中只加载一次，包含两个限流区和站点配置。保留原有证书验证路径以便续期。

```bash
sed "s/hub[.]example[.]com/$SITE/g" nginx.conf | sudo tee /etc/nginx/conf.d/mailflow.conf >/dev/null
sudo nginx -t && sudo systemctl reload nginx
curl -fsS "https://$SITE/api/auth-mode"
curl -sS -o /dev/null -w '%{http_code}\n' "https://$SITE/api/state"
sudo certbot renew --dry-run
```

预期分别为 `{"accounts":true}` 和未登录时的 `401`。使用自备证书时按证书提供方方式验证续期。确保续期成功后重新加载 Nginx。

## Outlook 个人版

只接普通企业 IMAP、QQ 和 163 可以跳过。服务器模式由管理员统一配置，用户不需要在客户端填写应用密钥。

1. 按[应用注册说明](https://learn.microsoft.com/entra/identity-platform/quickstart-register-app)在 Microsoft Entra 注册 Web 应用。选择支持任意组织目录和个人 Microsoft 账号。Web 回调地址为 `https://hub.example.com/api/callback`，替换为实际站点。
2. 添加 [Graph 委托权限](https://learn.microsoft.com/graph/permissions-reference) `User.Read`、`Mail.Read`、`Mail.ReadWrite`、`Mail.Send`。按组织要求批准。
3. 用 `sudoedit /etc/nxl-hub.env` 增加 `MS_ID` 和 `MS_SECRET` 两行，分别填写应用客户端 ID 和客户端密钥的值，格式为变量名、等号和值。记录到期日，提前轮换。
4. 若改用证书，上传公钥，配置 `MS_THUMBPRINT` 为不含冒号的证书指纹，移除 MS_SECRET。把 PEM 私钥保存在仅 root 可读的 `/etc/mailflow/client.key`。分别对两个服务运行 `sudo systemctl edit 服务名`，在 `[Service]` 下添加 `LoadCredential=ms-client.key:/etc/mailflow/client.key`，再执行 `sudo systemctl daemon-reload`。
5. 执行 `sudo systemctl restart mailhub mailhub-worker`。在浏览器登录站点，从「我的邮箱」添加 Outlook，每个邮箱单独完成授权。

## 7. 交付与验收

1. 把 `https://hub.example.com`、用户名和初始密码交付用户，指引其按[服务器模式指南](DESKTOP.md#服务器模式)登录。不要分发服务器密钥。桌面应用和浏览器均应显示「MailFlow 用户名」。
2. 用两个独立账号验证隔离。第一个账号添加两个不同域名的企业邮箱，各发一封带小附件的邮件，确认对方能下载并回复。第二个账号应看不到这些邮箱或规则。
3. 原邮箱和其他设备先关闭重复自动回复。选定一个邮箱，启用只匹配自有发件地址和唯一关键词的规则。退出客户端，从该地址发一封不匹配、一封匹配的邮件。等待后台轮询，核对「回复记录」和实际收件箱，完成后停用临时规则。普通轮询约每分钟一次，异常通常约十分钟后重试。[限频与附件说明](USAGE.md#自动回复边界)

## 排查问题

```bash
sudo systemctl status mailhub mailhub-worker --no-pager
sudo journalctl -u mailhub -u mailhub-worker -n 80 --no-pager
sudo nginx -t
```

| 现象 | 优先检查 |
| --- | --- |
| 仍显示企业邮箱登录 | 检查 /api/auth-mode、HUB_AUTH、前端是否与 API 同版，重启服务并刷新浏览器 |
| 502 或进程反复重启 | 先检查本机 8766、依赖路径、环境文件、域名 JSON 格式和文件权限 |
| 提交时报 403 | 检查 HTTPS 访问地址与 HUB_ORIGIN 是否完全一致，反向代理应保留 Origin 和 X-Hub |
| 429 | 登录失败过多或触发 Nginx 限流，停止重试，等待五分钟 |
| 未显示管理员预设选项 | 检查 HUB_DOMAINS 文件是否非空，重启两个服务，重新登录 |
| 能登录，无法添加邮箱 | 核对域名后缀、授权码、IMAP/SMTP 开关、证书和出站端口。两个服务都要能验证凭据 |
| 提示邮箱已有绑定 | 同一地址只能绑定给一个账号。核实归属后再处理，解绑会删除相关规则、索引和回复记录 |
| 无自动回复 | 检查后台服务、账号启用状态、匹配条件、规则保存时间和限频。试运行不会发信 |

## 保留原有企业认证

既有站点无需改配置。未设置 HUB_AUTH 时仍用原企业邮箱登录，必须保留 `MAIL_DOMAIN` 和 `MAIL_HOST`。原有主邮箱从同一主机使用 993 收信和 587 STARTTLS 发信，后台检查本机 127.0.0.1:4190 的 ManageSieve。此端口仅允许本机访问。该模式需已有 PostfixAdmin 的 pfa 数据库及 Dovecot。仅当缺少身份视图且实际表结构匹配时，由数据库管理员在 pfa 库执行以下 SQL。

```sql
CREATE VIEW hub_identity AS
SELECT username, extract(epoch FROM created)::text AS generation FROM mailbox WHERE active;
GRANT SELECT ON hub_identity TO mailhub;
```

不要向应用授予读取邮箱密码哈希的权限。现有站点升级时请同步安装新增的 hub_users.py，保留原来的环境变量和身份视图。

## 备份、升级与回退

- 站点密码保存为 Argon2id 哈希。邮箱凭据、令牌和规则附件由 HUB_KEY 加密，运行服务的身份可以解密。地址、主题、规则正文和事件等可能明文保存在数据库。限制备份和日志访问。
- 升级前在维护窗口先停后台和 API。用 `sudo -u mailhub pg_dump -Fc mailhub` 将输出重定向到受保护的备份文件，另行备份环境文件、域名 JSON、证书、服务配置、旧版代码与依赖。验证能恢复后再升级。
- 在新目录按同一提交重新构建前端和 Python 依赖。核对 schema.sql 变更后以数据库所有者执行，再切换代码、依赖和静态资源，重新加载 systemd 并启动两个服务。客户端检查更新不会部署服务器。
- 回退时保持后台停止，先恢复匹配的应用、配置和数据库，再核对已发记录，避免重复回复。先验证登录和数据隔离，最后启动后台。

### 1.2.4 升级顺序

先备份数据库，更新同一版本的 app.py、providers.py、worker.py 和网页资源，重启 API 与后台任务，再升级桌面端。此版本复用原有账户同步进度和回复记录表，无需新增 PostgreSQL 表。请让反向代理透传 GET /api/reply-boxes 和 POST /api/{i}/reply-claim，禁止缓存。未登录时前者应返回 401。旧客户端不参与跨模式防重，升级完成前不要同时开启重复规则。

本机首次解锁时会自动创建 SQLite 待校验队列。回退旧版前应先处理完该队列并关闭其中一端的自动回复。详见[使用指南](USAGE.md)。

### 1.3.0 升级顺序

1. 按照上面的维护步骤备份并停止 API 和后台任务。以数据库所有者在目标库重新执行 `schema.sql`，创建 `signatures` 表。保留原有加密密钥。桌面独立模式在解锁时自动建表。
2. 同步安装本版本 Python 文件（包括 `richmail.py`），使用更新后的 `requirements.txt` 安装含 nh3 的依赖。用 `npm ci && npm run build` 重建网页。请同时更新前端、API 和后台任务，避免旧版丢弃新增字段。
3. 按 `nginx.conf` 将请求体上限调到 `32m`，设置 `proxy_read_timeout 300s`。检查上游代理也能接收编码后的附件，执行 `sudo nginx -t && sudo systemctl reload nginx`。HTTP 413 表示需要检查各层上传限制。
4. 启动服务。登录后为一个测试邮箱保存签名并刷新核对，给自有邮箱发送带附件的邮件，检查签名、密送和下载。Outlook 大附件需要 Mail.ReadWrite 和 Mail.Send，上传方式见[微软官方说明](https://learn.microsoft.com/en-us/graph/outlook-large-attachments)。
