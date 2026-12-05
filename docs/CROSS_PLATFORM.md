# Jarvis Bridge 部署与验收

## 1. 准备 Python 和官方 Tunnel 客户端

选择 Python 3.12 和 `uv`。项目支持 Python 3.11 及以上，运行依赖锁定在 `uv.lock`。文本、扫描二维码和平台原生的语音转写使用这一虚拟环境即可。Node.js / FFmpeg 是部分媒体转换的可选组件。

```sh
uv sync --locked --no-dev --extra setup --python 3.12
```

从官方发布页选择系统架构对应的 ZIP，对照同一版本的 `SHA256SUMS.txt` 验证，再解压到当前服务账号控制的目录。macOS Apple Silicon 选择 `darwin-arm64`，常见 Windows 游戏电脑选择 `windows-amd64`，Linux 选择对应的 `amd64` 或 `arm64`。保持二进制和随附许可证。完整发行包含启动器及其他组件，另有官方 `tunnel-client-runtime-…` 运行时发行包。后者在本机通过了同一个 stdio 空闲测试，可用于减少驻留进程，更新版本时由操作者替换。[官方发布](https://github.com/openai/tunnel-client/releases/latest)

- macOS 默认状态目录为 `~/Library/Application Support/WeChat Dot Bridge`。
- Windows 默认状态目录为 `%LOCALAPPDATA%\WeChat Dot Bridge`，放在本机 NTFS 卷并使用同一个 Windows 账号。
- Linux 沿用 `~/.local/share/wechat-dot-bridge`。

以下命令从仓库根目录执行。可给 `tunnel` 在子命令前传入 `--directory` 指定其他私有目录，后续操作使用对应的 `bridge.json` 绝对路径。已经运行首选项目的用户可继续使用原配置和已有 SQLite 状态。切换前先停止同一微信绑定的旧接收服务。

## 2. 初始化、绑定微信

可参考仓库中的 [无密钥配置模板](../config/bridge.example.json)。实际配置保存在当前账号的私有状态目录。

macOS / Linux

```sh
./scripts/run-tunnel.sh init
bridge_dir="$HOME/Library/Application Support/WeChat Dot Bridge"  # Linux 改为上面的默认目录
python_bridge=.venv/bin/python
"$python_bridge" -m wechat_dot_bridge --config "$bridge_dir/bridge.json" login-start
"$python_bridge" scripts/render_login_qr.py --state-dir "$bridge_dir" --output "$bridge_dir/scan.png"
# 在图片查看器打开 scan.png，微信扫一扫并确认
"$python_bridge" -m wechat_dot_bridge --config "$bridge_dir/bridge.json" login-poll
```

Windows PowerShell

```powershell
.\scripts\run-tunnel.ps1 init
$bridgeDir = Join-Path $env:LOCALAPPDATA 'WeChat Dot Bridge'
$bridgeConfig = Join-Path $bridgeDir 'bridge.json'
$bridgePython = '.\.venv\Scripts\python.exe'
& $bridgePython -m wechat_dot_bridge --config $bridgeConfig login-start
& $bridgePython scripts/render_login_qr.py --state-dir $bridgeDir --output (Join-Path $bridgeDir 'scan.png')
Invoke-Item (Join-Path $bridgeDir 'scan.png')
& $bridgePython -m wechat_dot_bridge --config $bridgeConfig login-poll
```

`confirmed` 表示会话已保存。其他等待状态可再次执行 `login-poll`。仅在接口返回 `need_verifycode` 时用 `login-poll --verification-code` 隐藏输入手机收到的验证码。确认后删除二维码 PNG。若接口报 `dns_rejected`，检查 DNS 或代理设置。对于系统 DNS 返回 VPN 合成地址的环境，可在私有 `bridge.json` 中设置 `"weixin_dns": "google"`，此选项仅向解析服务发送腾讯主机名，HTTPS 仍验证腾讯证书。回调 DNS 独立配置。

有可复用的有效单账号绑定时，也可用 `import-binding <现有凭据路径>`。该文件及数据库均含凭据。扫码或导入后，确认只有这一处消费该微信绑定，再执行 `resume --confirm-single-consumer`。部署到另一台电脑时，可先停旧进程，使用 `backup` 生成私人 SQLite 快照，通过自己控制的方式转移。目标机先初始化空的状态目录，用 `restore-backup` 导入，核对队列与订阅，再恢复收信。备份含明文消息和凭据，应按同等安全等级保管。

## 3. 连接同一个 Jarvis

1. 在 OpenAI Platform 的组织 Tunnel 设置中创建或选择私人 Tunnel，关联 Jarvis 所属 ChatGPT 工作区或支持的个人上下文。创建需要 Tunnels Read + Manage，运行客户端与选用 Tunnel 需要 Tunnels Read + Use。还需 ChatGPT 侧允许自定义插件和事件任务。[Tunnel 设置](https://platform.openai.com/settings/organization/tunnels) · [官方 Tunnel 文档](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
2. 执行 `./scripts/run-tunnel.sh credentials --tunnel-bin "/absolute/path/to/tunnel-client"`，Windows 使用 `.\scripts\run-tunnel.ps1 credentials --tunnel-bin "C:\Tools\tunnel-client.exe"`。交互输入 Tunnel ID 和运行密钥，程序在私有目录生成 `.env`。密钥采用 Tunnel 运行权限，避免使用组织管理密钥。
3. 以上述系统包装脚本执行 `run`。使用完整发行包时可先运行 `doctor`。隐私诊断见本机 `status`，Tunnel 本机健康 URL 在 `tunnel-health.url` 中。ChatGPT 插件页添加自定义 MCP 服务器，连接类型选择 Tunnel，绑定私人 Tunnel，并把插件添加到**已有的 Jarvis**。私人访问主体仅限本人，工作区授权时以实际可访问者范围为准。[自定义 MCP](https://developers.openai.com/api/docs/guides/custom-mcp-server) · [MCP Events](https://developers.openai.com/plugins/build/mcp-events)
4. 在 Jarvis 建立 `weixin.message` 订阅。初始 `callback_hosts` 为空，第一次验证可能返回 `callback_not_allowed`。用 `get_weixin_status` 看安全字段 `observed_callback_host`，从可信官方来源核对此**精确主机名**，写入 `callback_hosts` 后重启，再尝试订阅。回调签名密钥由平台下发并存入私有数据库。源地址检查、证书校验及回调 challenge 均须成功。
5. 确认 `active_subscriptions=1`。从微信私聊发一条带唯一标记的文字，核对 Dot 触发、读取消息、工具排队、微信 API `accepted` 和手机上的一次可见回复。端到端验收应覆盖一条计划提醒和一条批准的任务结果。

可给 Jarvis 以下指令

> 订阅私人微信插件的 `weixin.message`。每次收到事件时，用 `read_weixin_message` 读取对应的 `message_id`，按我的指示处理，再用 `reply_weixin_message` 给同一来信回复。每次有意发送的回复使用稳定的 `reply_key`，进度回复可传 `final:false`。用 `get_weixin_send_status` 查询发送结果。发送状态为 `uncertain` 时请我从微信客户端确认。需要批准的工具和任务仍按现有权限执行。

主动提醒及任务结果需要在 `bridge.json` 中显式打开 `"dot_notifications": true`，重启并重新扫描插件工具。在 Jarvis 已获准的计划任务中明确使用 `send_weixin_notification`，每次发生使用不同且可重复计算的 `notification_key`，收到通知 ID 后可用 `get_weixin_notification_status` 查询。首次发送前先从微信私聊发一条消息以提供发送上下文。上下文过期后由本人发新消息恢复。Dot 的记忆、任务计划、插件权限和 Agent 执行保留在原 Dot。

## 4. 挂后台

用前台 `run` 验收后，先停止该进程，再切换到一种原生后台方式。

### Windows 任务计划程序

```powershell
# 登录后自动运行
.\scripts\install-windows-task.ps1
# 或在配置好同一 Windows 账号凭据后，二选一使用系统启动触发
# .\scripts\install-windows-task.ps1 -AtStartup
Start-ScheduledTask -TaskName 'Jarvis WeChat Dot Bridge'
.\scripts\status-windows.ps1
# 停止已经注册的后台任务
.\scripts\stop-windows.ps1
```

`-AtStartup` 由 Windows 任务计划程序使用所选当前账号凭据，可能需要管理员和“作为批处理作业登录”权限。没有网络权限的 S4U 不适用这个部署。任务使用隐藏窗口、限单实例和失败重启。前台验证进程可用 Ctrl+C 停止。需要移除自启动时再用 `Unregister-ScheduledTask`。[任务计划程序登录方式](https://learn.microsoft.com/en-us/windows/win32/taskschd/taskfolder-registertask)

### macOS launchd 与 Linux systemd

```sh
.venv/bin/python scripts/install_user_service.py
```

macOS 启动和停用

```sh
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/org.wechat-dot-bridge.tunnel.plist"
launchctl print "gui/$(id -u)/org.wechat-dot-bridge.tunnel"
# 停止和卸载当前会话的任务
launchctl bootout "gui/$(id -u)/org.wechat-dot-bridge.tunnel"
```

Linux 启动和停用

```sh
systemctl --user daemon-reload
systemctl --user enable --now jarvis-bridge.service
systemctl --user status jarvis-bridge.service
# 停止并取消用户服务自启动
systemctl --user disable --now jarvis-bridge.service
```

Linux 云服务器需要在登录前运行时，依照机器管理权限为该服务账号启用 systemd user lingering。macOS LaunchAgent 在账号登录后启动。前台仍可直接调用跨平台包装脚本。已有 Linux 安装也可以继续使用 [上游 systemd 安装器](INSTALL.md)。

## 5. 故障和本机通知

使用 `status`、`diagnose`、`queue`、`subscriptions` 和 `latency`，加相同的 `--config`。排查时宜查看固定错误分类。遇到 `uncertain` 先核对微信，普通回复可用原有 `resolve-send`，通知的状态可供人工核对。二维码失效、账号授权撤销或任务订阅过期时，按相应平台流程恢复。生产后台关闭原始 HTTP 日志和持久 stdout/stderr，完整 Tunnel 客户端的管理界面保留最多 256 条内存日志。

Windows 本机自动化以 UTF-8 标准输入提交，避免开放 IPC 端口。macOS / Linux 同样支持该 CLI。原有 Unix socket 在路径长度允许时继续可用，参见 [上游通知接口](NOTIFICATIONS.md)。

```sh
printf '%s' '备份完成' | .venv/bin/python -m wechat_dot_bridge --config "$bridge_dir/bridge.json" notify --key backup:2026-12-05
.venv/bin/python -m wechat_dot_bridge --config "$bridge_dir/bridge.json" notification-status NOTIFICATION_ID
```

Windows PowerShell 7 可使用 `$OutputEncoding = [System.Text.UTF8Encoding]::new($false)` 后用字符串管道执行同一个命令。需要仅由本机自动化发通知时，可用 `serve-local`。该模式只维护微信发送上下文，采集正式聊天时应使用 Tunnel 的 `serve`。
