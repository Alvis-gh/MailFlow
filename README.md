<p align="center"><img src="public/icon192.png" width="80" alt="MailFlow"></p>

# MailFlow · 自托管多邮箱工作台

把企业邮箱、Outlook、QQ 和网易 163 的来信放进同一个收件箱。按账号查看未读、收发附件、管理自动回复。使用服务器模式时，关掉电脑后服务器仍会处理符合规则的新来信。

[下载桌面版 1.1.0](https://github.com/Alvis-gh/MailFlow/releases/tag/v1.1.0) · [使用指南](docs/USAGE.md) · [自建服务](docs/DEPLOYMENT.md) · [路线图](ROADMAP.md) · [参与开发](CONTRIBUTING.md) · [MIT](LICENSE)

**1.1 桌面端**支持本地独立运行，也可连接现有站点。首次选择、添加邮箱、展开侧栏和签名升级请看[桌面指南](docs/DESKTOP.md)。[开发构建](https://github.com/Alvis-gh/MailFlow/actions/workflows/desktop.yml)与正式发布分开。

本地模式可直接连接邮箱服务商。服务器模式需要管理员提供的 HTTPS 站点和企业登录账号。项目不提供公共邮箱服务。

## 选择使用方式

| 平台 | 入口 |
| --- | --- |
| Web / PWA | 打开所在组织的 MailFlow 站点，支持安装的浏览器可添加到桌面 |
| macOS 11.3+ | [Apple 芯片 DMG](https://github.com/Alvis-gh/MailFlow/releases/download/v1.1.0/MailFlow_1.1.0_aarch64.dmg) · [Intel DMG](https://github.com/Alvis-gh/MailFlow/releases/download/v1.1.0/MailFlow_1.1.0_x64.dmg) |
| Windows x64 | [个人安装 EXE](https://github.com/Alvis-gh/MailFlow/releases/download/v1.1.0/MailFlow_1.1.0_x64-setup.exe) · [集中部署 MSI](https://github.com/Alvis-gh/MailFlow/releases/download/v1.1.0/MailFlow_1.1.0_x64_en-US.msi) |
| Linux x64 | [DEB](https://github.com/Alvis-gh/MailFlow/releases/download/v1.1.0/MailFlow_1.1.0_amd64.deb) · [RPM](https://github.com/Alvis-gh/MailFlow/releases/download/v1.1.0/MailFlow-1.1.0-1.x86_64.rpm) · [AppImage](https://github.com/Alvis-gh/MailFlow/releases/download/v1.1.0/MailFlow_1.1.0_amd64.AppImage) |

1.0.0 用户请手动安装一次 1.1.0，以后可从菜单栏或托盘选择「检查更新」。[校验文件](https://github.com/Alvis-gh/MailFlow/releases/download/v1.1.0/SHA256SUMS)可用于核对下载完整性。Apple 芯片 Mac 已验证启动，尚未公证。Windows 尚无发布者签名，Intel Mac、Windows 和 Linux 尚待真机验收。

## 第一次使用

1. **绑定邮箱**。创建本地空间或登录服务器后，打开「我的邮箱」。QQ 和 163 需要客户端授权码，Outlook 需要管理员先配置微软应用，再由用户授权。
2. **集中处理来信**。「所有收件箱」按时间合并邮件，滚动加载历史记录。打开未读邮件后同步状态。各页面独立记住上次选择的邮箱。
3. **设置自动回复**。例如让来自 `orders@example.com` 且主题含「询价」的邮件收到确认函。先试运行，再用测试邮箱核对回复记录。数字小的规则优先，每封来信最多命中一条。
4. **了解发送边界**。手动发送和规则回复均可添加附件，最多 10 个、共 2 MiB。自动回复有防循环和限频保护。请勿把敏感文件放进面向整个域名的规则。[查看具体限制](docs/USAGE.md#自动回复边界)

## 自托管架构

```mermaid
flowchart LR
  A[浏览器 / PWA] --> C[Nginx + Vue 3]
  B[Tauri 2 桌面端] -->|服务器模式| C
  B -->|本地模式| L[本机邮件引擎与 SQLite]
  C --> D[FastAPI]
  D --> E[(PostgreSQL)]
  F[Python 后台任务] --> E
  D --> G[IMAP / SMTP / Microsoft Graph]
  F --> G
  L --> G
```

服务器模式依赖已有的 PostfixAdmin、Dovecot 和 ManageSieve 环境。管理员可先检查[部署前提与身份视图](docs/DEPLOYMENT.md)，再准备服务端。客户端与浏览器分别登录，共享同一服务器上的邮箱绑定、规则和记录。

服务端可解密邮箱凭据，邮件索引和回复记录包含个人信息。部署前请阅读[安全说明](SECURITY.md)。公开反馈请只使用虚构地址与脱敏数据。

## 参与项目

欢迎提交跨平台测试结果、邮箱兼容问题和文档修正。先看[近期计划](ROADMAP.md)和[开发验证步骤](CONTRIBUTING.md)，再到 [Issues](https://github.com/Alvis-gh/MailFlow/issues) 反馈。

MailFlow 自有代码采用 [MIT 许可证](LICENSE)。第三方依赖保留各自的许可证。
