# 运行安全边界与回滚说明

[English](SAFETY.md) | 中文

本文档明确 `claude-ip-shield` 的运行安全边界、宿主修改范围与逐层回滚契约。私密安全漏洞报告请参阅 [SECURITY.md](SECURITY.md)，社区行为准则请参阅 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。

## `claude-ip-shield` 仅在明确确认后触碰的范围

所有工作流均从严格只读脚本 `skills/claude-ip-shield/scripts/audit_claude_ip.sh` 开始。在操作者确认时间戳备份、审阅精确 diff 或命令并明确批准之前，不会写入任何文件、代理规则或防火墙配置：

| 目标位置 | 精确修改范围 | 备份与护栏 |
|---|---|---|
| Clash Party 本地覆写（`clash-party-override.js` / `.yaml`） | 注入专用回环监听 `127.0.0.1:17896`、`REJECT` 兜底代理组与顶部 Claude/Aibo 路由规则 | 作为独立本地覆写保存，不篡改原有订阅配置 |
| Clash Party 系统 PAC（`clash-party.pac`） | 在 `http://127.0.0.1:10000/pac` 将 18 个 Anthropic/OAuth/FCM/合规端点严格指向 `PROXY 127.0.0.1:17896` | 独立 PAC 模板，可在 Clash Party 系统代理中一键关闭 |
| `~/.claude/settings.json` | 仅合并白名单内 6 个 `env` 代理键（`HTTP_PROXY`、`HTTPS_PROXY`、`http_proxy`、`https_proxy`、`NO_PROXY`、`no_proxy`） | 编辑前先生成时间戳备份（`~/.claude/settings.json.bak.<TIMESTAMP>`），保留所有其他键 |
| LuLu v4.6.0+ 偏好与规则 | 配置 `passiveMode=true`、`passiveModeAction=0`、`passiveModeRules=0`、`allowLocalHost=false`、`useAllowList=false` 及 Anthropic `Q6L2SF6YDW` 签名规则 | 全部通过 LuLu 图形界面配置，并使用 LuLu 原生 Export Rules 备份 |

## 绝不读取、打印、记录或修改的内容

- **零凭据与密钥接触**：`audit_claude_ip.sh` 与 Skill 绝不读取、打印、记录或传输 API Key（`ANTHROPIC_API_KEY`）、认证令牌、代理账号密码、浏览器 Cookie、订阅链接或节点名称。
- **零原始诊断泄露**：`--json` 与文本报告仅输出严格脱敏的布尔值、计数与枚举（`schemaVersion: 1`），绝不回显原始代理 URL、`NO_PROXY` 主机名、LuLu 活动 profile 名称、原始 `curl` stderr、原始 `main.log` 内容或用户 IP。
- **零提权操作**：`audit_claude_ip.sh` 绝不调用 `sudo` 且零磁盘写入；遇 root 权限 LuLu 文件不可读时返回退出码 `3`（`unverified`），绝不强行提权或伪造通过。
- **零无关改动与零遥测**：绝不修改无关 macOS 应用、系统文件、SSH 密钥或 Shell 配置，工具本身不含任何埋点或上报请求。

## 必须由人工完成的系统授权门禁

- **macOS Network Extension 授权**：在 **系统设置 → 通用 → 登录项与扩展** 中批准 LuLu 网络扩展必须由用户本人点击完成。
- **严禁绕过系统安全机制**：`claude-ip-shield` 绝不关闭 macOS SIP、Gatekeeper、代码签名校验或 TCC 权限控制。

## 逐层独立回滚

每一层均可独立撤回，不影响 macOS 其余网络功能：

1. **第 1 层（Clash Party）**：在 Clash Party 中解绑本地覆写并关闭系统代理 PAC，重载配置即可恢复。
2. **第 2 层（`~/.claude/settings.json`）**：从 `~/.claude/settings.json.bak.<TIMESTAMP>` 恢复，或仅删除 `env` 中上述 6 个代理键。
3. **第 3 层（LuLu）**：在 LuLu → **Rules** 中删除 Anthropic `Q6L2SF6YDW` 签名规则与 2 条目录兜底规则，按需恢复 `allowLocalHost`。

完整分步回滚与排错命令详见 [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md)。
