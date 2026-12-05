# 上游核查与接入选择

核查日期为 2026 年 12 月 5 日。两个参考仓库均可公开克隆，本地执行 `git fsck --full` 均通过。

| 项目 | 核查结论 |
| --- | --- |
| `cd233ljx/wechat-dot-bridge` | 当前实现基于 `01a343c746516a71af8fba0545bf14da80ac37a0`。包含源码、Python 锁文件、测试、MIT 许可证、第三方许可和既往部署记录。确认复用 iLink 登录及轮询、SQLite、MCP Events、回调验签、语音字段与附件支持。 |
| `openilink/openilink-app-slack` | 核查 `c64c56354d943ae5fa762bbc34a8ac8568d3ac26`。TypeScript 源码、锁文件和集成测试齐备。包元数据和 README 标注 MIT，Git 快照缺少 README 所引用的 `LICENSE`，GitHub 许可证接口返回 404。Slack Bolt Socket Mode、Hub webhook 和本地 SQLite 有源码实现，接入已有 Jarvis 的连接层需另行实现及验证。 |

[首选项目快照](https://github.com/cd233ljx/wechat-dot-bridge/tree/01a343c746516a71af8fba0545bf14da80ac37a0) · [Slack 项目快照](https://github.com/openilink/openilink-app-slack/tree/c64c56354d943ae5fa762bbc34a8ac8568d3ac26)

## MCP 直接接入

OpenAI 的 MCP Events 支持 dots，以及符合条件的 Work / Cloud 聊天。支持旧版 Streamable HTTP initialize 和 MCP 2.0 的 `2026-07-28`。Dot 订阅由所在工作区的自定义插件权限、事件任务权限和用户授权控制。私人 Tunnel 另受 Platform 组织的 Tunnels Read + Use 权限控制。创建或编辑 Tunnel 需要 Read + Manage。完整发行包和运行时包的 Apple Silicon ZIP 均通过官方 SHA-256 文件校验。官方发布页还提供 Windows x64、Windows ARM64、Linux x64 和 Linux ARM64。macOS 已通过真实 iLink 二维码请求与用户确认；目标 Dot 的实际事件订阅仍需账号侧授权。[MCP Events](https://developers.openai.com/plugins/build/mcp-events) · [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) · [Tunnel 官方发布](https://github.com/openai/tunnel-client/releases/latest)

## Slack 备用接入

可行链路为本人微信、OpeniLink Hub、Slack 工作区、Jarvis 的 Slack 身份，以及反向回复映射。需要本人扫码绑定 Hub、获准安装 Slack 应用、Slack App/Bot 凭据、最小范围和 Jarvis 的 Slack 消息权限。该仓库的 Hub 安装配置将 App Token 和 webhook secret 持久化到 SQLite。若考虑采用，应额外审核 Hub 对话和 Slack 频道的数据访问、留存、Bot 对 Bot 触发兼容性，以及通知如何反向匹配。当前没有这条链路的授权测试环境，保留调查结果，源码和依赖不加入交付仓库。各项性能比较见 [测试报告](PERFORMANCE.md)。[Slack 接入 Dot](https://learn.chatgpt.com/docs/dots/channels) · [备用项目部署说明](https://github.com/openilink/openilink-app-slack/tree/c64c56354d943ae5fa762bbc34a8ac8568d3ac26#readme)

## 依赖审查

用 `pip-audit` 核查锁定的 macOS 生产 Python 依赖。首次扫描报告四个包命中通告，部分条目因跨平台标记重复。升级 Pillow、cryptography、certifi 和 opentelemetry-api 后重跑。Pillow 的图片处理与 cryptography 的 iLink 媒体加密只在相关操作中加载。Windows 原生 DACL 使用锁定的 pywin32。可选 Node 编解码依赖用 `npm ci --ignore-scripts` 安装并扫描。复核结果和测试环境见 [测试报告](PERFORMANCE.md)。[Pillow 安全修复](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html) · [cryptography 更新记录](https://cryptography.io/en/stable/changelog/)
