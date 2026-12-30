# MailFlow 服务端部署

[项目首页](../README.md) · [使用指南](USAGE.md)

先在隔离的测试环境部署。桌面安装包不包含以下服务。示例假设数据库、企业邮箱和应用运行在同一台 Linux 主机，数据库名和本地端口与代码一致。

## 环境与身份验证

需要 Node.js 22.12+、Python 3.12、PostgreSQL 和已有 PostfixAdmin、Dovecot、ManageSieve 环境。样例服务使用 Linux 用户 mailhub 和 PostgreSQL 本地 peer 认证，需先建立同名角色和数据库，禁止授予超级用户权限。

在 PostfixAdmin 的 pfa 数据库由管理员创建最小只读视图，应用不读取密码哈希。

```sql
CREATE VIEW hub_identity AS
SELECT username, extract(epoch FROM created)::text AS generation FROM mailbox WHERE active;
GRANT SELECT ON hub_identity TO mailhub;
```

## 构建与数据库初始化

在项目目录构建并初始化独立数据库。

```sh
npm ci
npm test
npm run build
python3 -m pip install --target /opt/nxl-hub-env/libhub -r requirements.txt
sudo -u mailhub psql -d mailhub -v ON_ERROR_STOP=1 -f schema.sql
```

## 服务与配置

将后端文件与 dist 部署到 /opt/nxl-hub。参考 mailhub.service 建立两个 systemd 单元，后台单元将 ExecStart 改为 /usr/bin/python3 worker.py。将 nginx.conf 中的示例域名替换成实际主机名，先配置有效的 TLS 证书，再测试并加载配置。ManageSieve 仅允许本机通过 4190 访问。企业收信使用 993，提交使用 587 STARTTLS。

在服务器创建仅 root 可读的 /etc/nxl-hub.env。HUB_ORIGIN 为完整 HTTPS 源，不带尾斜线。MAIL_DOMAIN 为企业邮箱域名，MAIL_HOST 为 IMAP 与 SMTP 证书对应的主机名。HUB_KEY 使用 cryptography.fernet.Fernet.generate_key() 在服务器生成一次，单独加密备份。不要提交环境文件、数据库或凭据。

凭据以可解密形式加密保存，应用运行身份可解密。邮件索引、规则和记录不做字段加密，需限制服务器和备份访问。员工离职时禁用企业账号，并撤销相关授权、清理平台数据。

## Outlook 个人版

在 Microsoft Entra 注册 Web 应用，受支持账号选择任意组织目录及个人 Microsoft 账号。回调地址为 HUB_ORIGIN 加 /api/callback。使用 Microsoft Graph 委托权限 User.Read、Mail.Read、Mail.ReadWrite、Mail.Send。MSAL 默认请求离线访问。每位用户分别同意授权。服务器配置 MS_ID。使用证书时，向 Entra 上传公钥，设置 MS_THUMBPRINT 为证书指纹（去掉冒号），在两个 systemd 服务的 [Service] 下加入 `LoadCredential=ms-client.key:/etc/mailflow/client.key`，路径指向仅 root 可读的 PEM 私钥。执行 daemon-reload 后重启两个服务。证书到期前需轮换。未配置指纹时可改用 MS_SECRET。不要将客户端密钥写入前端。

参考 [Microsoft Graph 权限](https://learn.microsoft.com/graph/permissions-reference) 和 [应用注册说明](https://learn.microsoft.com/entra/identity-platform/quickstart-register-app)。

## 上线前验收

1. 确认两个 systemd 单元使用相同的环境、依赖和密钥。Web 进程监听本机 8766，后台进程单独运行。检查 Nginx 语法，确认外部只能通过 HTTPS 进入应用。
2. 使用两个测试账号分别登录，确认邮箱、规则和记录互相隔离。检查停用的企业账号无法继续访问。
3. 收发一封带无敏感内容附件的邮件。确认下载文件与原件一致，打开未读邮件后刷新页面核对计数。
4. 用独立测试邮箱按[使用指南](USAGE.md)验证匹配和不匹配的规则。退出客户端再次检查后台处理，测试结束后停用规则。
5. 升级前备份数据库、配置、密钥和旧版程序。在独立环境验证恢复后再切换。回退时先停后台进程，核对已发送记录，避免恢复旧数据后重复回复。
