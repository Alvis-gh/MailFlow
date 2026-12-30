# 参与 MailFlow

小修复可以直接提 Pull Request。涉及认证、数据库结构、跨平台权限或自动发送策略的改动，请先用虚构数据描述场景和预期行为。漏洞请按[安全说明](SECURITY.md)私下报告。

## 本地验证

从 main 新建分支。使用 Node.js 22.12+、Python 3.12 和独立虚拟环境。以下命令适用于 macOS 和 Linux。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
npm ci
npm run build
```

真实收发测试需要[独立测试服务器](docs/DEPLOYMENT.md)和自己控制的邮箱。不要连接生产账号。前端开发服务器只提供界面，完整登录需要 HTTPS 和同源 API。

### GitHub 自动打包

推送桌面端、前端、Python 源码或工作流变更到 main 时触发 [MailFlow desktop](.github/workflows/desktop.yml)。也可以在 Actions 中选择 MailFlow desktop → Run workflow。每个平台单独生成 Artifacts，包含安装包和 SHA256SUMS。此流程只上传构建产物，不创建公开 Release，不部署服务器端。Web 界面和后端代码变更仍按[部署指南](docs/DEPLOYMENT.md)部署。

安装 Rust stable 和 Tauri 2 的系统依赖，使用上述虚拟环境。在目标系统及对应 CPU 上运行以下命令。Mac 的 Apple 芯片和 Intel 分开构建，确保内置邮件引擎与主程序架构一致。

```sh
python -m pip install pyinstaller==6.22.3
python package_local.py
npm run build:local
npm run desktop
```

打包参数见工作流的 matrix。首次使用本地模式无需站点。服务器模式的服务地址由用户在运行时配置。

### 发布签名更新

1. 同步项目版本和锁文件，选择同一提交的四组构建产物。分别核对 SHA256SUMS 和安装结果，保留上一版安装包。自动构建不接触更新签名私钥。
2. 在可信发布电脑上将两份 Mac 的 .app.tar.gz、Windows EXE 与 MSI、Linux DEB、RPM 与 AppImage 放入仓库外的同一目录。另备两份 Mac DMG 用于手动安装。私钥及其同名 .pub 文件也放在仓库外。独立发行版需要先换成自己的公钥、清单地址和发布地址。
3. 运行 `python3 sign_release.py <产物目录> --key <私钥路径> --notes <公开更新说明文件>`。按提示输入密钥密码。每个安装目标都会生成绑定版本的签名，目录中同时生成 latest.json。
4. 将安装包、两份升级归档和校验文件发布到对应的 v版本号 Release。逐项核实公开下载地址及文件内容，最后才将生成的清单复制到 `updates/latest.json` 并提交。不要发布本地配置或密钥。仅增加 Release 不会通知客户端。
5. 用旧版本检查提示、暂缓、安装和重启。出现问题时撤下有问题的清单，修复后发布更高版本。客户端不会自动降级。

## 提交前

- 一次解决一个问题，在 PR 中写明复现方式、验证结果、未覆盖的平台和回退办法。
- 邮件逻辑改动请在本机验证匹配和不匹配情况，测试脚本及数据留在本机。涉及多账号的操作需验证其他账号未受影响。
- 只用 example.com 示例地址。不要上传真实截图、邮件原文、数据库、日志、证书、授权码或打包目录。
- 请确保有权按项目的 [MIT 许可](LICENSE) 提交改动，并保留第三方归属说明。
