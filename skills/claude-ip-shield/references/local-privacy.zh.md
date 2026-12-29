# 本地代理迁移与 Claude 隐私

[English](local-privacy.md) | 中文

<a id="dual-listener-migration"></a>

## 双监听迁移

通用混合端口以本机客户端配置为准。静态 PAC 中的 `127.0.0.1:17890` 仅为示例，使用静态副本前先核对端口。此模板将 `127.0.0.1:17896` 用作 Claude 专用口，将 `127.0.0.1:10000` 用作 PAC 服务端口。只读审计检查所有绑定地址上的常见默认 TCP 监听端口。如果专用口采用其中一个默认端口，审计会单独标记。监听状态只用于检查端口配置，无法据此识别进程或协议。

1. 备份活动代理配置并记录客户端当前设置。查明哪些使用方仍指向旧通用口，涵盖系统 PAC、Git、Shell 与服务环境、IDE 和长期运行的进程。
2. 在同一套通用分流配置下添加新的回环监听，同时保留旧监听。用无敏感信息的请求分别验证两个端口，再运行审计验证 Claude 专用口。重载配置会重启核心的客户端可能中断已有会话。需要连续服务时，使用热更新监听或独立管理的监听，并在切换使用方前确认两个端口都可用。
3. 将客户端的活动混合端口设为新端口，把旧端口保留为临时监听。Clash Party 的 [PAC 模板](../templates/clash-party.pac) 保留唯一的 `%mixed-port%` 占位符。客户端提供 PAC 时会替换该变量，HTTP 和 SOCKS5 复用同一个结果端口。读取 `127.0.0.1:10000` 返回的 PAC，确认通用域名走新端口，Claude 只走 `17896`。独立使用 PAC 时填入实际通用端口，或采用模板的静态示例 `17890`。[Clash Party PAC 编辑器](https://github.com/mihomo-party-org/clash-party/blob/smart_core/src/renderer/src/pages/sysproxy.tsx)
4. 更新通用 Git `http.proxy` 和指向旧端口的按 URL 覆写。同步通用 CLI 配置以及实际使用的 `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY` 和对应小写变量。重载受影响的 Shell、IDE 和后台进程，保留各自适用的绕行列表。Claude Code 的六个专用代理设置和 Claude 防火墙规则继续使用原端口。
5. 等旧端口上的在途连接自然排空，观察已建立的连接和周期重连的客户端。观察期结束后关闭临时监听。在 macOS **系统设置 → 网络 → 网络服务 → 详细信息 → 代理**，逐项检查 HTTP、HTTPS、SOCKS 等代理项，包括未启用但仍保存旧地址和端口的项目。获得授权后清除过期记录，保留生效的 PAC。用 `scutil --proxy` 验证生效的配置，用 `networksetup -getwebproxy`、`-getsecurewebproxy` 和 `-getsocksfirewallproxy` 逐网络服务核查历史设置。
6. 重跑审计，并在新通用端口发起无敏感信息的验证请求。切换期间某个使用方失败时，保持旧监听可用，先恢复该使用方的旧设置再重试。

<a id="dedicated-route-admission"></a>

## 专用线路准入

按主备顺序配置两个不同的独享静态节点，每个节点须能独立出站。Clash Party JS 与新版 FlClash 专用链均拒绝节点配置中的 `dialer-proxy`。使用静态 Clash Party YAML 或 Shadowrocket 模板时，操作者须逐一核对节点定义和独享归属，确认线路未依赖中转或共享池。链尾使用 `REJECT`，通用分组独立配置。

在 mihomo v1.19.34 中，全部探活失败时，`fallback` 会重新选中首项，也就是独享主节点。仅探活 URL 超时时，仍然可用的主隧道可以承载业务。主隧道断开时，请求在该节点拨号失败。配置的专用链不含直连或共享线路。需要无条件断流时，在 FlClash 选择 **Block**，或将 Clash Party JS 的节点列表设为 `[]`。[mihomo v1.19.34 fallback 实现](https://github.com/MetaCubeX/mihomo/blob/v1.19.34/adapter/outboundgroup/fallback.go)

<a id="preserve-the-official-macos-app"></a>

## 保留 macOS 官方客户端

使用官方签名的安装包。严禁使用 LiteLoaderCC、AntiCheck 等改包反检测补丁。替换 `app.asar` 会破坏 `Info.plist` 中 `ElectronAsarIntegrity` 记录的归档完整性。Ad-hoc 重签会替换厂商的 Developer ID 身份，使 LuLu 按 Anthropic Team ID `Q6L2SF6YDW` 匹配的规则失去依据，并可能破坏应用身份验证及支持环境中的 Apple `DCAppAttestService` 硬件证明。保留厂商签名，用 `codesign --verify --strict /Applications/Claude.app` 检查。[Electron ASAR 完整性](https://www.electronjs.org/docs/latest/tutorial/asar-integrity)、[Apple App Attest](https://developer.apple.com/documentation/devicecheck/validating-apps-that-connect-to-your-server)、[Apple 代码签名](https://developer.apple.com/documentation/technotes/tn3161-inside-code-signing-certificates/)

保留 `claude.ai` 的正常解析和证书校验。改写 `/etc/hosts` 会影响整个域名，包括登录和 API 请求。严禁导入私有根证书做 TLS 中间人拦截，或强拦 `/api/event_logging/v2/batch`、`/api/landfill/desktop/v1` 等同源遥测路径。篡改客户端和替换证书会改变客户端信任状态，可能触发完整性校验或信任异常。请使用官方隐私开关和适用的 Desktop 托管遥测策略。[Claude Desktop 防火墙与遥测](https://claude.com/docs/third-party/claude-desktop/firewall)

2026 年 12 月 28 日，Anthropic 确认已在服务端停用与 `umber-finch.bin` 相关的 Desktop 测试。安装包检查确认 Windows `20.3155.2` 和 macOS universal `19.39161.8` 已移除该文件。同日另行核查的 `darwin/arm64` 20.x 更新源仍返回 `20.3155.1`。这些版本分别对应不同构建和更新源。审计发现文件时，关注官方 `darwin/arm64` `20.3155.2+` 更新，日常编码也可使用 Claude Code CLI。[Anthropic 回应](https://x.com/addyosmani/status/2137276318526148657)、[macOS universal 发布索引](https://downloads.claude.ai/releases/darwin/universal/RELEASES.json)、[Claude Desktop 更新说明](https://support.claude.com/en/articles/10065433-install-claude-desktop)

`claude_desktop_bundle` 在解压资源路径和 `Contents/Resources/app.asar` 目录索引中查找 `umber-finch.bin`。审计只读取归档头和索引，跳过包内文件正文，应用保持原样。确认命中时，`details.umberFinchLocation` 给出相对于应用包的位置。未确认命中且资源路径或归档索引无法核验时，告警带有 `details.asarIssue: "asar_unverified"`。该告警中的 `umberFinchPresent: false` 表示结果尚未确定。这些告警沿用原有的退出状态和 JSON 格式。

## Sentry 缓存与 Duet 小组件

Sentry 队列为 `[]` 时，持久化上下文仍可能存在。已观察到的版本中，`scope_v3.json` 最多保留 100 条近期面包屑，还可保存用户与指纹字段。审计只报告存在性与计数。若决定清理，先完全退出 Claude.app，再检查并一并清理 `~/Library/Application Support/Claude/sentry/` 下的 `scope_v3.json`、`dump-organizations.json` 和 `queue/`。重启后可再次审计，应用运行时可能重建这些文件。

审计在本地解析队列和作用域文件，统计队列条目和面包屑数量，对 `dump-organizations.json` 只检查是否存在。报告不包含缓存原文。计数为 `0` 表示空，`null` 表示缺失或无法计数。缓存目录无法访问时，该项返回 `skip` 并标记 `cache_unavailable`。审计不改动文件和权限。

注册后保持默认状态的 Claude Duet 小组件，即使未添加到桌面也可能被系统启用。不使用时，以当前用户运行 `pluginkit -e ignore -i com.anthropic.aibo.macOS.widget`。用 `pluginkit -e default -i com.anthropic.aibo.macOS.widget` 恢复默认选举状态。`pluginkit -e use -i com.anthropic.aibo.macOS.widget` 会显式启用小组件。通过 `pluginkit -m -i com.anthropic.aibo.macOS.widget` 核查状态，再用 `codesign --verify --strict "/Applications/Claude Duet.app"` 验证厂商签名完好。审计只查询小组件状态和扩展进程。

确认获准或正在运行时，审计会告警。没有确认上述状态且查询结果不完整时，该项返回 `skip`。字段为 `null` 表示状态未知。审计不改变小组件的启用设置。

<a id="three-web-privacy-controls"></a>

## 网页端三项隐私设置

登录后打开 [Claude 隐私设置](https://claude.ai/#settings/data-privacy-controls)，逐项核对以下三个选项。默认值和界面名称可能随账户或地区而异。本地审计无法确认这些设置。共享报告时请省略 Cookie 值和账户标识。

1. 打开 **您的隐私选择（Your Privacy Choices）→ 管理（Manage）→ 拒绝所有（Reject All）**，在界面确认显示 **仅限必要 Cookie（Essential Cookies Only）**。
2. 关闭 **位置元数据（Location metadata）**。关闭后，使用位置的功能不会再采用从连接 IP 推断的近似城市或地区。Anthropic 仍为安全与服务资格单独处理位置信息。[Anthropic 位置说明](https://privacy.claude.com/en/articles/11186740-does-claude-use-my-location)
3. 关闭 **帮助改进 Claude（Help improve Claude）**，部分账户显示 **帮助改进我们的 AI 模型（Help improve our AI models）**。重新打开设置确认开关状态。[Anthropic 模型改进说明](https://privacy.claude.com/en/articles/12109829-how-do-i-change-my-model-improvement-privacy-settings)

<a id="before-you-press-send"></a>

## 点击发送前

将网页端和 Desktop 输入框视为可能在提交前就会存储或处理内容的区域。自动补全和提示建议可能处理输入片段。草稿可能保存在本地，启用草稿同步时还可能实时同步。崩溃转储可能包含部分进程内存。具体收集、上传及留存取决于功能、版本和数据政策。本地审计不检查提示词、草稿、请求正文或崩溃转储。

处理高敏未公开代码或未发表研究构想时，使用组织批准且输入范围明确的 Claude Code CLI 工作流，或使用零数据留存（ZDR）条款覆盖所用模型和功能的 API 工作区。CLI 仍会发送模型输入，可能在本地保留会话文件，并受账户适用的数据政策约束。[Anthropic ZDR 工作区说明](https://support.claude.com/en/articles/16824617-turn-on-data-retention-for-a-workspace-in-a-zero-data-retention-organization)
