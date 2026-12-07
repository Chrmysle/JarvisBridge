# JarvisBridge

通过微信与已有的 OpenAI Dot 私聊。JarvisBridge 在本机运行，接收微信来信并通过 MCP Events 交给原有 Dot，再把进度、回复和已配置的任务通知发回微信。

**当前为 0.1.0 实验性版本，面向本人单账号私聊。** 支持原生 Python 部署，提供 macOS、Windows 和 Linux 启动方式。Windows 自启动与长期运行、目标 Linux 云主机部署仍待完整实机验收。

## 能做什么

- 文字聊天，同一条来信可以先回进度，再回结果；长回复自动分段。
- 收取和回传图片、文件、视频，读取文本附件，处理引用内容。
- 接收微信语音及平台提供的转写；其他音频转换需要可选编解码器。
- 保存待处理消息和发送状态，提供输入提示、备份与故障恢复。
- 通过私人插件发送已配置的 Dot 提醒与任务结果。macOS / Linux 也可通过本机 Unix socket 提交通知。

各能力的验证范围见 [能力与微信端验收记录](docs/CAPABILITIES.md)。

## 开始使用

接入 dot 聊天需要已有 dot、个人开发者插件权限，以及仅自己可用的 [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) 和 [MCP Events](https://developers.openai.com/plugins/build/mcp-events) 能力。先确认账户具备这些条件，再准备 Python 3.11+ 和 uv。

在源码目录安装锁定的依赖。

```bash
uv sync --locked --all-extras
```

按跨平台部署指南安装官方 Tunnel 运行时、微信扫码绑定，再把私人插件接入已有 Dot。[跨平台部署](docs/CROSS_PLATFORM.md) · [Dot 接入](docs/DOT_SETUP.md)

插件应只供自己使用。消息和附件保存在本机私有目录；dot 读取后的内容仍会进入你的 OpenAI 会话。发送结果不确定时会保留 `uncertain`，由你核对后处理。

## 文档

- [本机通知接口](docs/NOTIFICATIONS.md) · [排查、升级和备份](docs/OPERATIONS.md) · [微信端验收步骤](docs/ACCEPTANCE.md)
- [架构](docs/ARCHITECTURE.md) · [上游与依赖调查](docs/RESEARCH.md) · [性能报告](docs/PERFORMANCE.md)
- [贡献指南](CONTRIBUTING.md) · [变更记录](CHANGELOG.md) · [安全报告](SECURITY.md)

## 实现与致谢

Python、官方 MCP SDK、AnyIO、HTTPCore、Standard Webhooks 和 SQLite 负责协议与运行机制，依赖版本保存在 `uv.lock`。

微信协议参考 [Tencent/openclaw-weixin](https://github.com/Tencent/openclaw-weixin)，微信通道和会话生命周期参考 [cc-connect](https://github.com/chenhg5/cc-connect) 的固定版本；参考版本、调用链和适配差异见 [上游审查](docs/UPSTREAM_AUDIT.md)。

原创代码采用 [MIT](LICENSE)，第三方来源见 [NOTICE](NOTICE.txt)。本项目与 OpenAI、腾讯无隶属或背书关系。
