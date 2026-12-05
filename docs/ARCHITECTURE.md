# Jarvis Bridge 架构

```mermaid
flowchart LR
    W[本人微信私聊]
    I[腾讯 iLink HTTPS]
    P[Python Bridge]
    Q[(SQLite)]
    T[OpenAI Secure MCP Tunnel]
    D[现有 Jarvis Dot]
    A[本机任务]

    W <-->|文字、语音与附件| I
    P <-->|长轮询、发送及确认| I
    P <-->|事务、任务状态和重试| Q
    P -->|签名 MCP Events 回调| D
    D <-->|发现、读取、回复与主动通知工具| T
    T <-->|本机 MCP stdio| P
    A -->|私有 SQLite 提交通知或 Unix socket| P
```

iLink 适配器以二维码绑定单一微信所有者。入口验证账号、发件人、消息方向和完成状态，之后才入库。SQLite 在同一个事务提交消息、去重记录、发送上下文和更新 cursor。只解析合规的本人来信。已发送的 bot 消息从接收路径过滤，主动通知写入独立出站队列，避免自激事件。上游已支持微信提供的 voice 文本、有界媒体下载和 AES 解密、图片预览、文件/图片暂存与回传。语音缺少平台转写时，保留可用的语音附件；附件识别、理解与生成由 Dot 及用户授权决定。

事件协议由 MCP Python SDK 2.3 处理 stdio 帧和 MCP 数据类型，应用层提供 Events 发现、订阅、取消和 Standard Webhooks 验证。已批准的域名仅允许 HTTPS，解析结果必须为公网 IP，TCP 连接固定到通过检查的地址，原主机名用于 TLS。禁止跟随重定向。通知事件只携带不透明消息 ID，Jarvis 经私人 Tunnel 读取正文。重试保留事件 ID，并更新签名时间。事件接收、平台任务被调度、读取正文、发送受理和手机可见分别记录。

标准库 SQLite 用于持久化绑定、cursor、队列、分段回复、订阅、幂等键和处理租期。回复提交与真正发送分离。明确拒绝可按状态重试；网络中断或进程崩溃后，若无法判断微信是否接收，将该发送置为 `uncertain`，待本人核查。主动通知要求明确启用工具，以单一绑定所有者为固定收件人。

AnyIO 运行在 asyncio 上。来信、工具提交和媒体完成唤醒相关 worker。系统保留低频检查来恢复持久重试及跨进程 SQLite 写入。正常收信依赖长轮询，短的空响应有频率下限。微信网络错误采用最长 30 秒的指数退避和抖动。事件回调采用有上限的指数退避。阻塞 HTTP 和 SQLite 操作经有界工作线程执行。空闲期将 Pillow 和加密模块延后到实际媒体操作。

| 平台 | 状态保护和单实例 | 进程与 IPC |
| --- | --- | --- |
| macOS | POSIX 模式、`flock`，识别系统的 `/var` 和 `/tmp` 别名 | launchd；路径够短时保留本机 Unix socket，也可用 CLI |
| Windows | 仅当前账号、SYSTEM 和本机 Administrators 的 Windows DACL；拒绝重解析点；原生字节范围锁 | 任务计划程序、Job Object 管理后台进程树；SQLite CLI 提交，无 TCP 通知监听 |
| Linux | POSIX 模式、`flock` | systemd 用户服务；Unix socket 或 CLI |

运行密钥由私人 `.env` 管理，扫码获得的微信凭据和平台签名密钥留在私人状态数据库。客户端到服务器使用 stdio，Tunnel 健康接口只绑回环。微信来源核验、插件权限、平台任务权限和 Dot 对具体任务的批准构成端到端授权。详细实施见 [部署和验收](CROSS_PLATFORM.md)。
