# 运行安全边界与回滚说明

[English](SAFETY.md) | 中文

本文档明确 `Claude-Gargantua` 的运行安全边界、宿主修改范围与逐层回滚契约。私密安全漏洞报告请参阅 [SECURITY.md](SECURITY.md)，社区行为准则请参阅 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。

## `Claude-Gargantua` 仅在明确确认后触碰的范围

所有工作流均从严格只读脚本 `skills/claude-ip-shield/scripts/audit_claude_ip.sh` 开始。在操作者确认时间戳备份、审阅精确 diff 或命令并明确批准之前，不会写入任何文件、代理规则或防火墙配置：

| 目标位置 | 精确修改范围 | 备份与护栏 |
|---|---|---|
| Clash Party 本地覆写（`clash-party-override.js` / `.yaml`） | 注入专用回环监听 `127.0.0.1:17896`、`REJECT` 兜底代理组与顶部 Claude/Aibo 路由规则 | 作为独立本地覆写保存，不篡改原有订阅配置 |
| Clash Party 系统 PAC（`clash-party.pac`） | 在 `http://127.0.0.1:10000/pac` 将 26 个 Anthropic/OAuth/FCM/合规端点严格指向 `PROXY 127.0.0.1:17896` | 独立 PAC 模板，可在 Clash Party 系统代理中一键关闭 |
| `~/.claude/settings.json` | 仅合并白名单内 6 个 `env` 代理键（`HTTP_PROXY`、`HTTPS_PROXY`、`http_proxy`、`https_proxy`、`NO_PROXY`、`no_proxy`） | Clash Party：编辑前人工备份。FlClash `setup.sh`：先把已有文件备份为 `~/.claude/settings.json.claude-egress-*.bak`，再一次性原子替换；安装期间文件若被改动，则停止且不写入 |
| LuLu v4.6.0+ 偏好与规则（Clash Party，或走 PAC 的 FlClash） | 配置 `passiveMode=true`、`passiveModeAction=0`、`passiveModeRules=0`、`allowLocalHost=false`、`useAllowList=false` 及 Anthropic `Q6L2SF6YDW` 签名规则 | 全部通过 LuLu 图形界面配置，并使用 LuLu 原生 Export Rules 备份 |
| FlClash 用户态文件（`flclash/setup.sh`） | 写入 `~/.config/claude-egress/`、`~/Library/LaunchAgents/local.claude-egress.core.plist`、`~/Library/LaunchAgents/local.claude-egress.menu.plist`、`~/Applications/Claude Route.app` 与 `~/Applications/Claude Browser.app` | 拒绝符号链接、硬链接、非本安装器所有的 plist 及非套接字 `control.sock`；校验单监听 `REJECT` 优先配置；替换前先做快照，恢复失败时保留快照。全程不用 `sudo` |
| FlClash PAC 服务（`flclash/setup.sh pac-install`，可选） | 写入 `~/Library/LaunchAgents/local.claude-egress.pac.plist`，以及 `~/.config/claude-egress/` 下的 `claude.pac`、`pac_server.py`、`pac.log` | 在回环地址提供 `http://127.0.0.1:10000/pac`。macOS「自动代理配置」由用户设置。PAC 仍在使用或设置无法核实时，`pac-remove` 会拒绝执行 |
| FlClash `pf` 防火墙（`flclash/killswitch.sh`） | 安装 `/Library/LaunchDaemons/local.claude-egress.killswitch.plist` 与 `/Library/Application Support/claude-egress/pf.rules`，并可能启用 `pf` | 须由用户本人加 `sudo` 执行；只有这些规则已生效且未被改动时，`status` 才算通过。`remove` 会删掉 daemon 与规则文件，但可能保留 `pf` 启用状态 |

## 绝不读取、打印、记录或修改的内容

- 不接触凭据与密钥：`audit_claude_ip.sh` 与 Skill 绝不读取、打印、记录或传输 API Key（`ANTHROPIC_API_KEY`）、认证令牌、代理账号密码、浏览器 Cookie、订阅链接或节点名称。
- 不泄露原始诊断信息：`--json` 与文本报告仅输出严格脱敏的布尔值、计数与枚举（`schemaVersion: 1`），绝不回显原始代理 URL、`NO_PROXY` 主机名、LuLu 活动 profile 名称、原始 `curl` stderr、原始 `main.log` 内容或用户 IP。
- 不回显原始 hosts 或 Base URL：`audit_claude_ip.sh` 仅输出匹配到的域名、计数、布尔值与域名类别；绝不打印完整 `ANTHROPIC_BASE_URL`、凭据、hosts 注释或无关地址，也绝不修改 `/etc/hosts`。
- 不做提权操作：`audit_claude_ip.sh` 绝不调用 `sudo` 且不写磁盘；遇 root 权限 LuLu 文件不可读时返回退出码 `3`（`unverified`），绝不强行提权或伪造通过。
- 不动无关宿主配置且无遥测：绝不修改无关 macOS 应用、系统文件、SSH 密钥或 Shell 配置，工具本身不含任何埋点或上报请求。

## 网络层防护边界

代理、PAC/中继规则、LuLu 与 `pf` 控制 Claude 连接的去向并阻断直连回落，但无法检查或阻止允许请求内部发送的数据，例如提示词、文件、账号标识、工作目录、Git 上下文或登录邮箱。遥测变量与自定义 `ANTHROPIC_BASE_URL` 不会移除模型请求数据或全部后台流量；完整边界与 `includeGitInstructions` 选项见[架构指南](skills/claude-ip-shield/references/architecture-and-layers.md#network-layer-boundary)。

需要用 `claude remote-control` 时，关闭非必要流量或功能开关的变量（`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`、`CLAUDE_CODE_DISABLE_FEATURE_FLAGS`、`DISABLE_GROWTHBOOK`）以及非 Anthropic 的 `ANTHROPIC_BASE_URL` 会让它不可用；`DISABLE_TELEMETRY`/`DO_NOT_TRACK` 的版本与 Trusted Devices 条件见 [remote-control 说明](skills/claude-ip-shield/references/architecture-and-layers.md#claude-remote-control-trade-off)。

保留官方应用签名，避免修改同源遥测链路。网页端开关、缓存清理和预发送边界见[官方客户端](skills/claude-ip-shield/references/local-privacy.zh.md#preserve-the-official-macos-app)与[输入边界](skills/claude-ip-shield/references/local-privacy.zh.md#before-you-press-send)。

## 必须由人工完成的系统授权门禁

- macOS Network Extension 授权：在 **系统设置 → 通用 → 登录项与扩展** 中批准 LuLu 网络扩展必须由用户本人点击完成。
- 严禁绕过系统安全机制：`Claude-Gargantua` 绝不关闭 macOS SIP、Gatekeeper、代码签名校验或 TCC 权限控制。

## 逐层独立回滚

每一层均可独立撤回，不影响 macOS 其余网络功能：

1. 第 1 层（Clash Party）：在 Clash Party 中解绑本地覆写并关闭系统代理 PAC，重载配置即可恢复。
2. 第 1 层（FlClash）。先退出 Claude 应用。使用 PAC 时，在 macOS 上关闭每个已配置网络服务的「自动代理配置」，再运行 `bash skills/claude-ip-shield/flclash/setup.sh pac-remove`。确认退出码为 `0` 后继续。运行 `bash skills/claude-ip-shield/flclash/setup.sh uninstall`，确认退出码为 `0` 后再移除 LuLu 规则。该命令会卸载核心、释放 `127.0.0.1:17896`，并移除核心和菜单的 LaunchAgents 及两个应用。保留 `~/.config/claude-egress/` 和 `settings.json` 代理键。使用 TUN 时，在 FlClash 中解绑 `flclash/flclash-relay.js`。
3. 第 2 层（`~/.claude/settings.json`）：按三种备份情况处理——若生成了备份（如 FlClash 的 `settings.json.claude-egress-*.bak` 或 Clash Party 人工备份），先比对安装后的改动，只撤回那 6 个 `env` 代理键；若因首次创建文件而无备份，只删除这 6 个键（仅当没有其他内容时才删文件）；若因这 6 个键原本已锁定而无备份，请查找自己更早的备份或手动修改这 6 个键。
4. 第 3 层（LuLu）：在 LuLu → **Rules** 中删除 Anthropic `Q6L2SF6YDW` 签名规则与 2 条目录兜底规则，按需恢复 `allowLocalHost`。
5. 第 3 层（`pf`，FlClash）：运行 `sudo sh skills/claude-ip-shield/flclash/killswitch.sh remove`，删除 `/Library/LaunchDaemons/local.claude-egress.killswitch.plist` 与 `/Library/Application Support/claude-egress/pf.rules`，注意 `pf` 可能仍保持启用。

完整分步回滚与排错命令详见 [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md)（Clash Party）与 [skills/claude-ip-shield/references/flclash.md](skills/claude-ip-shield/references/flclash.md)（FlClash）。
