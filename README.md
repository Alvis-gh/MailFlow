# MailFlow

面向企业员工的多邮箱应用，支持 Web、PWA 和 macOS、Windows、Linux 桌面端。Vue 3 和 TypeScript 提供中文界面，FastAPI 处理登录与邮箱操作，PostgreSQL 保存数据，独立 Python 进程在浏览器关闭后继续轮询。

## 桌面版

首次打开 MailFlow，输入企业提供的 HTTPS 邮箱中心地址，例如 `https://hub.example.com`。确认站点归属后使用本人的企业邮箱登录。桌面客户端与浏览器使用独立会话。已绑定的邮箱、规则和回复记录都从同一台服务器读取。桌面客户端关闭或离线时，已启用的服务器规则继续执行。

- macOS 通用 DMG 同时包含 Apple 芯片和 Intel 版本。将应用拖入「应用程序」。测试版本使用临时签名，尚未经过 Apple 公证。
- Windows x64 可选 EXE 或 MSI，选择一种即可。测试包没有发布者签名。
- Linux x64 可选 DEB、RPM 或 AppImage。AppImage 需有执行权限。系统需具备相应 WebKitGTK 和桌面运行环境，托盘显示取决于桌面支持。
- 托盘菜单提供「新窗口写邮件」「刷新邮箱」「服务器设置」和「退出 MailFlow」。关闭主窗口后可从托盘重新打开，也可再次启动应用。未保存的内容请在刷新或更换服务器前另行保留。
- 登录系统时启动和未读提醒默认关闭，可从托盘设置。未读提醒按总未读数增加触发，只显示数量，不显示邮件内容。后台休眠或系统通知权限可能影响提示。
- 桌面端可在左侧切换深色模式。写信与规则编辑支持将附件拖到添加区域。预览支持不超过 512 KiB 的常见文本文件和不超过 8 MiB 的 PNG、JPEG、WebP。其他文件请下载后使用对应软件打开。
- 客户端在线加载 Vue 界面。网页更新后刷新即可使用，原生程序升级需重新安装。当前没有离线邮件库。更换站点前请先退出旧账号。若微软要求使用外部浏览器，可以在 Web 版完成账号绑定，再刷新客户端。

### GitHub 自动打包

推送 `desktop/`、`src-tauri/` 或工作流文件到 main 时触发 [MailFlow desktop](.github/workflows/desktop.yml)。也可以在 Actions 中选择 MailFlow desktop → Run workflow。每个平台单独生成 Artifacts，包含安装包和 SHA256SUMS。此流程只上传构建产物，不创建公开 Release，不部署服务器端。Web 界面和后端代码变更仍按下方方式部署。

本地安装 Node.js 22.12+、Rust stable 和 Tauri 2 的系统依赖，再运行以下命令。首次开发需准备单独部署的 MailFlow 站点。

```sh
npm ci
npm run build
node --test test_*.mjs
cargo test --manifest-path src-tauri/Cargo.toml --locked --release
npm run desktop
```

在对应系统运行 `npm run desktop:build`。构建 macOS 通用包前运行 `rustup target add aarch64-apple-darwin x86_64-apple-darwin`，然后执行 `npm run desktop:build -- --target universal-apple-darwin --bundles dmg`。服务地址只在运行时写入本机配置，仓库和安装包无需包含服务器密钥、邮箱授权码和用户数据。

## 使用方法

1. 每名员工用自己的企业邮箱登录。平台通过 IMAP 验证密码，使用邮箱地址及创建时间区分员工。
2. 进入「我的邮箱」添加 QQ 或网易 163 邮箱。先在原网站开启 IMAP 和 SMTP，输入客户端授权码。Outlook.com、Hotmail 和 Microsoft 365 使用微软授权，须先完成下方应用注册。
3. 在「自动回复」新建规则。按完整地址或带 @ 的域名匹配，可同时要求主题包含关键词。每条规则单独配置回复正文、优先级和生效时段。时间按浏览器本地时区输入。
4. 新规则默认停用。确认原邮箱没有重复规则，启用后用「试运行」检查匹配。试运行只模拟地址、主题和当前生效时间，不发送邮件。正式验证请用自己控制的另一邮箱发一封不匹配的对照邮件和一封匹配邮件，再查「回复记录」。
5. 支持安装的浏览器可在网站菜单中选择安装应用，手机可添加到主屏幕。退出登录仅结束网页会话。第三方账号解绑会删除站内规则和索引，不删除源邮箱邮件。还应在原服务撤销不再使用的授权。

## 自动回复边界

- 数字小的优先，同分按创建顺序。精确域名不包含子域。只处理绑定且规则保存后收到的新邮件，超过 24 小时的来信不补发。
- 相同邮件标识只预留一次发送。每邮箱 24 小时最多 50 封，对同一发件人最多一次。自动通知、回执、退信和部分列表邮件会被跳过。检测到企业邮箱已有活动 Sieve 脚本时跳过发送。
- Outlook 收件箱收到企业域经 Brevo 单独投递的邮件时，若微软的 SPF、DKIM、DMARC 均通过，SPF 信封域属于 sender-sib.com，签名和发件域与企业域一致，并有 Brevo 标记，可忽略自动附带的退订头。仍检查列表、群发、抄送、系统地址和自动回复标记。此判断依赖微软提供的认证头和 Brevo 的标记格式，不能保证识别所有群发邮件。
- 同一用户绑定的不同邮箱可按完整发件地址或域名触发回复。发件地址与收信账号相同则跳过。防循环、Brevo 验证和限频仍生效。仅处理收件箱新信，不重放历史邮件。

- 已提交仅表示服务商接受请求。发送结果不明确时不自动重试。发件人地址可能被伪造，请勿在模板内放入私密资料。
- 邮件正文按需读取并按纯文本展示。支持单收件人发送、附件下载及自动标记已读，不做全文归档或 SMTP 已发送文件夹补存。首次 IMAP 同步最近 40 封，后续分批读取。Graph 轮询最近 50 封，高流量时可能漏掉窗口之外的邮件。通常每分钟同步，异常后等待约十分钟，可手动请求同步。
- 试运行版本。已用临时企业账号验证收发、隔离与重复保护。第三方账号需在各自环境验证后再投入业务。

## 部署

需要 Node.js 22.12+、Python 3.12、PostgreSQL 和已有 PostfixAdmin、Dovecot、ManageSieve 环境。样例服务使用 Linux 用户 mailhub 和 PostgreSQL 本地 peer 认证，需先建立同名角色和数据库，禁止授予超级用户权限。

在 PostfixAdmin 的 pfa 数据库由管理员创建最小只读视图，应用不读取密码哈希。

```sql
CREATE VIEW hub_identity AS
SELECT username, extract(epoch FROM created)::text AS generation FROM mailbox WHERE active;
GRANT SELECT ON hub_identity TO mailhub;
```

在项目目录构建并初始化独立数据库。

```sh
npm ci
npm test
npm run build
python3 -m pip install --target /opt/nxl-hub-env/libhub -r requirements.txt
sudo -u mailhub psql -d mailhub -v ON_ERROR_STOP=1 -f schema.sql
```

将后端文件与 dist 部署到 /opt/nxl-hub。参考 mailhub.service 建立两个 systemd 单元，后台单元将 ExecStart 改为 /usr/bin/python3 worker.py。将 nginx.conf 中的示例域名替换成实际主机名，先配置有效的 TLS 证书，再测试并加载配置。ManageSieve 仅允许本机通过 4190 访问。企业收信使用 993，提交使用 587 STARTTLS。

在服务器创建仅 root 可读的 /etc/nxl-hub.env。HUB_ORIGIN 为完整 HTTPS 源，不带尾斜线。MAIL_DOMAIN 为企业邮箱域名，MAIL_HOST 为 IMAP 与 SMTP 证书对应的主机名。HUB_KEY 使用 cryptography.fernet.Fernet.generate_key() 在服务器生成一次，单独加密备份。不要提交环境文件、数据库或凭据。

凭据以可解密形式加密保存，应用运行身份可解密。邮件索引、规则和记录不做字段加密，需限制服务器和备份访问。员工离职时禁用企业账号，并撤销相关授权、清理平台数据。

## Outlook 个人版

在 Microsoft Entra 注册 Web 应用，受支持账号选择任意组织目录及个人 Microsoft 账号。回调地址为 HUB_ORIGIN 加 /api/callback。使用 Microsoft Graph 委托权限 User.Read、Mail.Read、Mail.ReadWrite、Mail.Send。MSAL 默认请求离线访问。每位用户分别同意授权。服务器配置 MS_ID。使用证书时，向 Entra 上传公钥，设置 MS_THUMBPRINT 为证书指纹（去掉冒号），在两个 systemd 服务的 [Service] 下加入 `LoadCredential=ms-client.key:/etc/mailflow/client.key`，路径指向仅 root 可读的 PEM 私钥。执行 daemon-reload 后重启两个服务。证书到期前需轮换。未配置指纹时可改用 MS_SECRET。不要将客户端密钥写入前端。

参考 [Microsoft Graph 权限](https://learn.microsoft.com/graph/permissions-reference) 和 [应用注册说明](https://learn.microsoft.com/entra/identity-platform/quickstart-register-app)。

## 同页邮箱视图

收件箱、自动回复、回复记录和我的邮箱分别记住选中的邮箱。偏好按登录账号保存在当前浏览器，刷新后仍有效。解绑后，对应页面恢复显示全部邮箱。

在「自动回复」「回复记录」和「我的邮箱」中，点击侧栏邮箱或使用下拉框只筛选当前列表，保留搜索文字。选择「全部邮箱」可取消筛选。在「我的邮箱」点击「打开收件箱」可进入对应邮箱。

「所有收件箱」按时间合并多个账号，滚动到列表底部会自动加载较早邮件。每次按需从对应账号读取 30 封。账号旁显示服务商报告的收件箱未读总数，读取失败时显示横线。合并草稿箱和已发送邮件各显示每个账号最近 30 封。点邮箱地址可展开文件夹并单独翻页，每页最多 30 封。搜索、未读筛选和排序只作用于当前列表。点击未读邮件并成功加载正文后同步已读，自动预览和后台收信保留原状态。已绑定的 Outlook 账号需在「我的邮箱」逐个重新授权 Mail.ReadWrite，无需解绑。回复和转发使用该邮件所属账号，以纯文本发送，不附带原附件。手机上点「文件夹」切换账号，阅读时点「返回」回到列表。

## 自动回复有效期

新建规则默认勾选「不限时长」，仍需单独启用。可指定开始时间，留空则从启用时生效。取消勾选后须填写结束时间。不限时长的规则保存为 `end: null`，原有定时规则仍按已保存的结束时间执行。回复频率和防循环限制保持不变。

## 附件

写邮件、回复和转发可手动添加文件，最多 10 个非空文件，合计不超过 2 MiB。自动回复仅附带该规则保存的固定附件，附件内容加密保存，删除规则时一并删除。升级前用数据库所有者执行 schema.sql 中新增的 ALTER TABLE 语句，并把反向代理请求体限制调整为 4m，再更新 Web 服务和后台任务。

普通文件可下载，单个最大 8 MiB。IMAP 原始邮件大于 12 MiB 时仅预览部分内容。Outlook 仅列出第一批最多 100 个附件中的普通文件。内嵌对象、云端引用和较大文件请到原邮箱查看。
