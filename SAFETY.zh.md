# 运行安全边界与回滚说明

[English](SAFETY.md) | 中文

仅在获准管理的设备和网络上使用本项目，遵守服务条款和访问限制。疑似漏洞请按 [SECURITY.md](SECURITY.md) 处理，骚扰等行为问题请参阅 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。

## 改动前的确认

获准检查本地状态后，先用 `skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline` 进行只读审计。逐项审阅命令或差异，做好带日期的备份，每次改动前征得批准。安装和移除命令一旦执行就可能改动系统。

| 目标位置 | 精确修改范围 | 备份与护栏 |
|---|---|---|
| Clash Party 本地覆写（`clash-party-override.js` / `.yaml`） | 注入专用回环监听 `127.0.0.1:17896`、`REJECT` 兜底代理组与顶部 Claude/Aibo 路由规则 | 作为独立本地覆写保存，不篡改原有订阅配置 |
| Clash Party 系统 PAC（`clash-party.pac`） | 在 `http://127.0.0.1:10000/pac` 将 26 个 Anthropic/OAuth/FCM/合规端点严格指向 `PROXY 127.0.0.1:17896` | 独立 PAC 模板，可在 Clash Party 系统代理中一键关闭 |
| `~/.claude/settings.json` | 仅合并白名单内 6 个 `env` 代理键（`HTTP_PROXY`、`HTTPS_PROXY`、`http_proxy`、`https_proxy`、`NO_PROXY`、`no_proxy`） | Clash Party：编辑前人工备份。FlClash `setup.sh`：先把已有文件备份为 `~/.claude/settings.json.claude-egress-*.bak`，再一次性原子替换；安装期间文件若被改动，则停止且不写入 |
| LuLu v4.6.0+ 偏好与规则（Clash Party，或走 PAC 的 FlClash） | 配置 `passiveMode=true`、`passiveModeAction=0`、`passiveModeRules=0`、`allowLocalHost=false`、`useAllowList=false` 及 Anthropic `Q6L2SF6YDW` 签名规则 | 全部通过 LuLu 图形界面配置，并使用 LuLu 原生 Export Rules 备份 |
| FlClash 用户态文件（`flclash/setup.sh`） | 写入 `~/.config/claude-egress/`、`~/Library/LaunchAgents/local.claude-egress.core.plist`、`~/Library/LaunchAgents/local.claude-egress.menu.plist`、`~/Applications/Claude Route.app` 与 `~/Applications/Claude Browser.app` | 拒绝符号链接、硬链接、非本安装器所有的 plist 及非套接字 `control.sock`；校验单监听 `REJECT` 优先配置；替换前先做快照，恢复失败时保留快照。全程不用 `sudo` |
| FlClash PAC 服务（`flclash/setup.sh pac-install`，可选） | 写入 `~/Library/LaunchAgents/local.claude-egress.pac.plist`，以及 `~/.config/claude-egress/` 下的 `claude.pac`、`pac_server.py`、`pac.log` | 在回环地址提供 `http://127.0.0.1:10000/pac`。macOS「自动代理配置」由用户设置。PAC 仍在使用或设置无法核实时，`pac-remove` 会拒绝执行 |
| FlClash `pf` 防火墙（`flclash/killswitch.sh`） | 安装 `/Library/LaunchDaemons/local.claude-egress.killswitch.plist` 与 `/Library/Application Support/claude-egress/pf.rules`，并可能启用 `pf` | 须由用户本人加 `sudo` 执行；只有这些规则已生效且未被改动时，`status` 才算通过。`remove` 会删掉 daemon 与规则文件，但可能保留 `pf` 启用状态 |

## 如何判断审计结果

审计会读取本地设置、hosts 条目、应用文件、日志及相关防火墙偏好。即使报告省略了敏感值，原文件仍可能包含这些信息。请将文本和 JSON 报告留在本地，对外仅提供合成示例中的检查项名称和状态。

`--offline` 跳过在线 PAC 获取和外部探测。本地检查仍可能查看监听状态或尝试连接回环端口。去掉 `--offline` 后，审计可能获取配置的 PAC，并访问 Claude、Anthropic 和 Sift 的服务端点。请先核对目标并取得许可。

| 退出码 | 处理方式 |
|---|---|
| `0` | 即使总体结果为 `pass`，仍要查看 `warn` 和 `skip` 项。 |
| `1` | 暂停并排查失败项。失败优先于 `unverified`。 |
| `2` | 修正命令参数后再检查。 |
| `3` | 手动补充核验，例如无法读取的 LuLu 规则或 FlClash 运行状态。 |

审计无需 `sudo`，结果只反映当时状态，单次检查不能保证持续防护。客户端更新、配置变动或切换网络后请重新检查。必要检查尚未完成时，保持相关应用关闭。

## 网络层防护边界

代理、PAC/中继规则、LuLu 与 `pf` 控制 Claude 连接的去向并阻断直连回落，但无法检查或阻止允许请求内部发送的数据，例如提示词、文件、账号标识、工作目录、Git 上下文或登录邮箱。遥测变量与自定义 `ANTHROPIC_BASE_URL` 不会移除模型请求数据或全部后台流量；完整边界与 `includeGitInstructions` 选项见[架构指南](skills/claude-ip-shield/references/architecture-and-layers.md#network-layer-boundary)。

需要用 `claude remote-control` 时，关闭非必要流量或功能开关的变量（`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`、`CLAUDE_CODE_DISABLE_FEATURE_FLAGS`、`DISABLE_GROWTHBOOK`）以及非 Anthropic 的 `ANTHROPIC_BASE_URL` 会让它不可用；`DISABLE_TELEMETRY`/`DO_NOT_TRACK` 的版本与 Trusted Devices 条件见 [remote-control 说明](skills/claude-ip-shield/references/architecture-and-layers.md#claude-remote-control-trade-off)。

保留官方应用签名，避免修改同源遥测链路。网页端开关、缓存清理和预发送边界见[官方客户端](skills/claude-ip-shield/references/local-privacy.zh.md#preserve-the-official-macos-app)与[输入边界](skills/claude-ip-shield/references/local-privacy.zh.md#before-you-press-send)。

## 必须由人工完成的系统授权门禁

- macOS Network Extension 授权：在 **系统设置 → 通用 → 登录项与扩展** 中批准 LuLu 网络扩展必须由用户本人点击完成。
- 严禁绕过系统安全机制：`Claude-Gargantua` 绝不关闭 macOS SIP、Gatekeeper、代码签名校验或 TCC 权限控制。

## 逐层独立回滚

先退出相关应用，逐层核对改动。系统代理和防火墙设置可能影响其他应用，回滚前后都要确认共享设置。

1. 第 1 层（Clash Party）：在 Clash Party 中解绑本地覆写并关闭系统代理 PAC，重载配置即可恢复。
2. 第 1 层（FlClash）。先退出 Claude 应用。使用 PAC 时，在 macOS 上关闭每个已配置网络服务的「自动代理配置」，再运行 `bash skills/claude-ip-shield/flclash/setup.sh pac-remove`。确认退出码为 `0` 后继续。运行 `bash skills/claude-ip-shield/flclash/setup.sh uninstall`，确认退出码为 `0` 后再移除 LuLu 规则。该命令会卸载核心、释放 `127.0.0.1:17896`，并移除核心和菜单的 LaunchAgents 及两个应用。保留 `~/.config/claude-egress/` 和 `settings.json` 代理键。使用 TUN 时，在 FlClash 中解绑 `flclash/flclash-relay.js`。
3. 第 2 层（`~/.claude/settings.json`）：按三种备份情况处理——若生成了备份（如 FlClash 的 `settings.json.claude-egress-*.bak` 或 Clash Party 人工备份），先比对安装后的改动，只撤回那 6 个 `env` 代理键；若因首次创建文件而无备份，只删除这 6 个键（仅当没有其他内容时才删文件）；若因这 6 个键原本已锁定而无备份，请查找自己更早的备份或手动修改这 6 个键。
4. 第 3 层（LuLu）：在 LuLu → **Rules** 中删除 Anthropic `Q6L2SF6YDW` 签名规则与 2 条目录兜底规则，按需恢复 `allowLocalHost`。
5. 第 3 层（`pf`，FlClash）：运行 `sudo sh skills/claude-ip-shield/flclash/killswitch.sh remove`，删除 `/Library/LaunchDaemons/local.claude-egress.killswitch.plist` 与 `/Library/Application Support/claude-egress/pf.rules`，注意 `pf` 可能仍保持启用。

完整分步回滚与排错命令详见 [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md)（Clash Party）与 [skills/claude-ip-shield/references/flclash.md](skills/claude-ip-shield/references/flclash.md)（FlClash）。
