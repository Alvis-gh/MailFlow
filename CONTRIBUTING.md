# 参与 MailFlow

小修复可以直接提 Pull Request。涉及认证、数据库结构、跨平台权限或自动发送策略的改动，请先用虚构数据描述场景和预期行为。漏洞请按[安全说明](SECURITY.md)私下报告。

## 本地验证

从 main 新建分支。使用 Node.js 22.12+、Python 3.12 和独立虚拟环境。以下命令适用于 macOS 和 Linux。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -v
npm ci
npm run build
node --test test_*.mjs
```

查看测试输出中的跳过项。真实收发测试需要[独立测试服务器](docs/DEPLOYMENT.md)和自己控制的邮箱。不要连接生产账号。前端开发服务器只提供界面，完整登录需要 HTTPS 和同源 API。

### GitHub 自动打包

推送 `desktop/`、`src-tauri/` 或工作流文件到 main 时触发 [MailFlow desktop](.github/workflows/desktop.yml)。也可以在 Actions 中选择 MailFlow desktop → Run workflow。每个平台单独生成 Artifacts，包含安装包和 SHA256SUMS。此流程只上传构建产物，不创建公开 Release，不部署服务器端。Web 界面和后端代码变更仍按[部署指南](docs/DEPLOYMENT.md)部署。

本地安装 Node.js 22.12+、Rust stable 和 Tauri 2 的系统依赖，再运行以下命令。首次开发需准备单独部署的 MailFlow 站点。

```sh
npm ci
npm run build
node --test test_*.mjs
cargo test --manifest-path src-tauri/Cargo.toml --locked --release
npm run desktop
```

在对应系统运行 `npm run desktop:build`。构建 macOS 通用包前运行 `rustup target add aarch64-apple-darwin x86_64-apple-darwin`，然后执行 `npm run desktop:build -- --target universal-apple-darwin --bundles dmg`。服务地址只在运行时写入本机配置，仓库和安装包无需包含服务器密钥、邮箱授权码和用户数据。

## 提交前

- 一次解决一个问题，在 PR 中写明复现方式、验证结果、未覆盖的平台和回退办法。
- 邮件逻辑改动请增加匹配与不匹配测试。涉及多账号的操作需验证其他账号未受影响。
- 只用 example.com 示例地址。不要上传真实截图、邮件原文、数据库、日志、证书、授权码或打包目录。
- 请确保有权按项目的 [MIT 许可](LICENSE) 提交改动，并保留第三方归属说明。
