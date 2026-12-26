<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/hero-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/hero-light.svg" />
    <img alt="Claude-Gargantua：macOS 主力、iOS 伴生与 Windows CLI Fail-Closed IP 防护" src=".github/assets/hero-dark.svg" width="780" />
  </picture>

  <p>
    <img alt="Claude-Gargantua 黑洞主图" src=".github/assets/gargantua-banner.jpg" width="780" />
  </p>

  <p><strong>连光都逃不出去，真实 IP 也一样。</strong></p>

  <p>
    <a href="https://github.com/wscffaa/Claude-Gargantua/actions/workflows/test-skill.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/wscffaa/Claude-Gargantua/test-skill.yml?style=flat-square&label=CI" /></a>
    <a href="https://github.com/wscffaa/Claude-Gargantua/releases"><img alt="Release" src="https://img.shields.io/github/v/release/wscffaa/Claude-Gargantua?style=flat-square&color=F59E0B&label=release" /></a>
    <img alt="Platform: macOS Primary · iOS / Win CLI" src="https://img.shields.io/badge/platform-macOS%20Primary%20%C2%B7%20iOS%20%2F%20Win%20CLI-111827?style=flat-square&logo=apple&logoColor=white" />
    <img alt="Stack: Clash Party + LuLu v4.6+" src="https://img.shields.io/badge/stack-Clash%20Party%20%2B%20LuLu%20v4.6%2B-D97706?style=flat-square" />
    <a href="https://github.com/wscffaa/Claude-Gargantua/discussions"><img alt="Discussions" src="https://img.shields.io/github/discussions/wscffaa/Claude-Gargantua?style=flat-square&color=6366F1&label=discussions" /></a>
    <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-38BDF8?style=flat-square" /></a>
  </p>

  <p>
    <a href="#多平台支持矩阵">支持平台</a> ·
    <a href="#快速开始">快速开始</a> ·
    <a href="#核心特性一览">特性一览</a> ·
    <a href="#四层-fail-closed-防护契约">四层架构</a> ·
    <a href="#同类工具对比">工具对比</a> ·
    <a href="#官方软件与校验">官方软件</a> ·
    <a href="#常见问题安全与排错">常见问题</a> ·
    <a href="README.md">English</a> | <strong>简体中文</strong>
  </p>
</div>

# Claude-Gargantua

[English](README.md) | 中文

> [!IMPORTANT]
>
> **macOS 主力（免虚拟机 · Clash Party + LuLu v4.6+）· iPhone 伴生 · Windows CLI 社区实验。** 代理节点掉线或手滑切到直连，一次就可能把家庭宽带 IP 漏给 Anthropic。开虚拟机隔离很吃内存，还得把本机开发环境重配一遍。手动折腾分流规则、PAC 和防火墙又费时易错，把本 Skill 交给 AI Agent 加载一次，就能先做只读审计，再逐层用 `REJECT` 兜底把出口锁死。修改任何宿主配置前请先阅读 [SAFETY.zh.md](SAFETY.zh.md)。

## 多平台支持矩阵

| 平台 | 支持级别 | 技术栈与入口 | 覆盖客户端 | 安全边界 |
|---|---|---|---|---|
| **macOS** | **主力方案（官方维护）** | Clash Party `127.0.0.1:17896 -> REJECT` + PAC `:10000` + LuLu v4.6+ 被动模式 + `audit_claude_ip.sh` | Desktop、Duet（`Aibo`）、Code CLI | 完整四层 fail-closed（按应用 `*:* -> Block` 内核级规则） |
| **macOS + FlClash** | **社区实验（按需选用）** | `skills/claude-ip-shield/flclash/`：专用 mihomo 核心 `127.0.0.1:17896`、菜单栏选线器、独立 Chrome 配置、pf 防火墙 | Code CLI、Chrome 里的 Claude；Desktop 经 FlClash TUN | 手动选线并以 `REJECT` 兜底；pf 阻断对 Anthropic 公开地址段的直连 |
| **iPhone (iOS)** | **伴生方案（规则层）** | Shadowrocket 配置模板（`shadowrocket-iphone.conf`）+ 配置指南（`iphone-shadowrocket.md`） | Claude iOS、Claude Duet iOS | 规则层 fail-closed（`ipv6=false`、`block-quic=all-proxy`、`fallback->REJECT`）；iOS 无 LuLu 同级按应用断网开关 |
| **Windows CLI** | **社区实验（按需选用）** | `examples/windows-cli/`（由 [@GHOSTAWOPS](https://github.com/GHOSTAWOPS) 贡献，sing-box AnyTLS `127.0.0.1:17896` + 事务式 WFP 过滤器） | 仅原生 `claude.exe` | 仅提供源码按需选用；不含浏览器、MCP 与 WSL；由贡献者在 Windows 上实测，维护者未在实机验证 |

快速入口：[iPhone Shadowrocket 配置指南](skills/claude-ip-shield/references/iphone-shadowrocket.md) 与 [配置模板](skills/claude-ip-shield/templates/shadowrocket-iphone.conf) · [Windows CLI 社区实验示例](examples/windows-cli/README.md)（由 [@GHOSTAWOPS](https://github.com/GHOSTAWOPS) 贡献）。

## 快速开始

### 一句话复制给 AI Agent（Copy-to-Agent）

支持 Claude Code、Codex、Antigravity、Cursor 与 OpenCode。默认先只读审计、改前备份、逐层确认（点击代码块右上角复制）：

```text
Install wscffaa/Claude-Gargantua, run skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline first (read-only), summarize any gaps across Clash Party (127.0.0.1:17896), ~/.claude/settings.json, and LuLu (including 127.0.0.1:10000 for Claude Desktop/Duet), and walk me through guided setup one layer at a time with explicit confirmation before any change.
```

**用的是 FlClash？**（macOS，社区实验）改为复制下面这句。它会配好专用核心、菜单栏选线器、Claude 专用浏览器和 pf 防漏防火墙。你只需填写节点、在 FlClash 里挂一个脚本，并为防火墙输入一次密码。详见 [FlClash 指南](skills/claude-ip-shield/references/flclash.md)。

```text
Install the wscffaa/Claude-Gargantua skill and set up its FlClash route on this Mac by following references/flclash.md: run bash flclash/setup.sh check first (read-only), tell me what will change and ask once before installing, then guide me through adding my nodes, attaching the FlClash script and turning on the firewall.
```

### 方式一：跨宿主 Agent Skill（`skills.sh`）

```sh
npx skills add wscffaa/Claude-Gargantua
```

### 方式二：Claude Code 原生插件市场

```text
/plugin marketplace add wscffaa/Claude-Gargantua
/plugin install gargantua@claude-gargantua
```

### 方式三：30 秒只读审计

修改任何宿主配置前先运行内置只读审计脚本（零写入；绝不打印 API Key、代理凭据、`NO_PROXY` 主机名、活动 profile 名称、原始 `curl` stderr 或用户 IP；为兼容既有调用方，`skills/claude-ip-shield/` 目录路径完整保留）：

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
```

需要离线安装包或独立模板？可直接从 [GitHub Releases](https://github.com/wscffaa/Claude-Gargantua/releases) 下载 macOS Skill 压缩包、脱敏 `shadowrocket-iphone.conf`、Windows CLI 示例压缩包与 `SHA256SUMS.txt`。

## 核心特性一览

<table>
  <tr>
    <td width="54%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg" />
        <source media="(prefers-color-scheme: light)" srcset=".github/assets/architecture-light.svg" />
        <img alt="四层 fail-closed 防护架构" src=".github/assets/architecture-dark.svg" width="100%" />
      </picture>
    </td>
    <td width="46%">
      <h3>1. 四层 Fail-Closed 隔离</h3>
      <p>将 Claude 流量锁定到专用回环监听（<code>127.0.0.1:17896</code>，<code>udp: false</code>），直连以 <code>REJECT</code> 结尾的 <code>fallback</code> 组，并配合本地 fail-closed PAC（<code>http://127.0.0.1:10000/pac</code>）。即使切到 Global/Direct 模式或全部住宅节点离线，也会直接阻断而非漏走本地宽带。</p>
    </td>
  </tr>
  <tr>
    <td width="46%">
      <h3>2. 原生覆盖 macOS Claude 全家桶（免 VM）</h3>
      <p>按 Apple TeamID（<code>Q6L2SF6YDW</code>）直接在宿主机管住 <strong>Claude Desktop</strong>（<code>com.anthropic.claudefordesktop</code>）、<strong>Claude Helper</strong>（<code>com.anthropic.claudefordesktop.helper</code>）、<strong>Claude Duet（<code>Aibo</code>）</strong>（<code>com.anthropic.aibo.macOS</code>）与 <strong>Claude Code CLI</strong>（<code>com.anthropic.claude-code</code>），同时对 <code>ShipIt</code>、<code>chrome_crashpad_handler</code> 与 2 条目录兜底执行 <code>*:*</code> 纯阻断，不占虚拟机内存和磁盘，也不用迁移开发环境。</p>
    </td>
    <td width="54%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/claude-family-dark.svg" />
        <source media="(prefers-color-scheme: light)" srcset=".github/assets/claude-family-light.svg" />
        <img alt="macOS Claude 全家桶覆盖" src=".github/assets/claude-family-dark.svg" width="100%" />
      </picture>
    </td>
  </tr>
  <tr>
    <td width="54%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/before-after-pac-dark.svg" />
        <source media="(prefers-color-scheme: light)" srcset=".github/assets/before-after-pac-light.svg" />
        <img alt="LuLu 10000 端口 PAC 修复前后对比" src=".github/assets/before-after-pac-dark.svg" width="100%" />
      </picture>
    </td>
    <td width="46%">
      <h3>3. 修复 LuLu 10000 端口 PAC 拦截</h3>
      <p>LuLu 开启 <code>allowLocalHost=false</code> 时，拦截 Clash Party 本地 PAC（<code>127.0.0.1:10000</code>）会导致 Electron 退回 <code>(direct)</code> 并永久报 <code>net::ERR_INVALID_HANDLE (-5)</code>。只给 Claude GUI 应用放行 <code>127.0.0.1:10000</code>，即可恢复 <code>(proxied)</code> 与 <code>0</code> 报错，且不放宽任何外网权限。</p>
    </td>
  </tr>
  <tr>
    <td width="46%">
      <h3>4. 30 秒只读审计</h3>
      <p><code>audit_claude_ip.sh</code> 原生解码 <code>NSKeyedArchiver</code> LuLu plist、校验本地 PAC（<code>--pac-file</code> 或在线 <code>scutil</code>）、检查可选隐私环境变量（<code>telemetry_env</code>）与残留未链接 CLI 版本（<code>stale_versions</code>）、巡检 <code>~/Library/Logs/Claude/main.log</code> 中的 <code>[bootPreconnect]</code> 与 <code>ERR_INVALID_HANDLE</code>，并执行隔离 <code>curl -q --noproxy ''</code> 探针。退出码：<code>0</code> 通过、<code>1</code> 失败、<code>2</code> 参数错误、<code>3</code> 待人工核验。</p>
    </td>
    <td width="54%">
      <img alt="Claude-Gargantua 只读终端审计演示" src=".github/assets/audit-demo.gif" width="100%" />
    </td>
  </tr>
</table>

<details>
<summary>查看脱敏文本输出样例与 <code>--json</code> 格式说明</summary>

```text
claude-ip-shield audit (port=17896, pacPort=10000, offline=true)
  [PASS      ] software: All core applications detected
  [PASS      ] listener: Dedicated loopback listener active on 127.0.0.1:17896
  [PASS      ] settings: All 4 proxy keys pinned to loopback port 17896 with safe IPv4/IPv6 loopback NO_PROXY
  [PASS      ] lulu_preferences: LuLu active passive mode verified (disabled=false, passiveMode=true, action=0, rules=0, allowLocalHost=false, useAllowList=false)
  [UNVERIFIED] lulu_rules: LuLu rules plist requires root to read; verify the Anthropic Q6L2SF6YDW rules and 2 block-only directory fallbacks in LuLu UI
  [SKIP      ] pac: Skipped live PAC check in --offline mode (pass --pac-file to audit a local PAC file)
  [SKIP      ] claude_desktop_log: Claude Desktop main.log not found; skipped log health check
  [SKIP      ] probe_claude_trace: Skipped in --offline mode
  [SKIP      ] probe_anthropic_api: Skipped in --offline mode
  [SKIP      ] probe_siftscience: Skipped in --offline mode
Overall: UNVERIFIED (pass=4 warn=0 unverified=1 fail=0 skip=5)
```

传入 `--json` 可输出紧凑结构化 JSON（`schemaVersion: 1`，仅含严格脱敏的布尔值、计数与枚举，绝不包含原始代理 URL、凭据、日志原文或 profile 名称）。

</details>

## 支持的应用与 Agent 宿主

<p>
  <img alt="Clash Party" src="https://img.shields.io/badge/Clash%20Party-supported-10B981?style=flat-square" />
  <img alt="LuLu v4.6+" src="https://img.shields.io/badge/LuLu-v4.6%2B%20Passive-0EA5E9?style=flat-square" />
  <img alt="Claude Desktop" src="https://img.shields.io/badge/Claude%20Desktop-protected-111827?style=flat-square" />
  <img alt="Claude Duet" src="https://img.shields.io/badge/Claude%20Duet%20(Aibo)-protected-6366F1?style=flat-square" />
  <img alt="Claude Code CLI" src="https://img.shields.io/badge/Claude%20Code%20CLI-protected-111827?style=flat-square" />
  <img alt="Codex" src="https://img.shields.io/badge/Codex-skill%20ready-334155?style=flat-square" />
  <img alt="Antigravity" src="https://img.shields.io/badge/Antigravity-skill%20ready-334155?style=flat-square" />
  <img alt="Cursor" src="https://img.shields.io/badge/Cursor-skill%20ready-334155?style=flat-square" />
  <img alt="OpenCode" src="https://img.shields.io/badge/OpenCode-skill%20ready-334155?style=flat-square" />
</p>

## 四层 Fail-Closed 防护契约

| 层级 | 组件 | 强制 Fail-Closed 契约 |
|---|---|---|
| 第 1 层 | Clash Party（`clash-party-override.js` / `.yaml` + `clash-party.pac`） | 专用 `127.0.0.1:17896`（`udp: false`）直连以 `REJECT` 结尾的 `fallback` 组（`empty-fallback: REJECT`，绝不 `DIRECT`）；阻断 Claude/Aibo UDP/443（QUIC），路由 Claude 进程、Anthropic 域名、8 个验证/遥测域名与 STUN 端口（`3478`、`19302`），同时将非 Claude P2P STUN 与其他 AI 工具排除在专用住宅组之外；提供本地 fail-closed PAC（`http://127.0.0.1:10000/pac`），将 26 个 Anthropic/OAuth/验证/遥测/FCM/合规端点严格指向 `PROXY 127.0.0.1:17896` 且零 `DIRECT` 回退 |
| 第 2 层 | `~/.claude/settings.json` | 将 `HTTP_PROXY`、`HTTPS_PROXY`、`http_proxy`、`https_proxy` 锁定为 `http://127.0.0.1:17896`，`NO_PROXY`/`no_proxy` 包含不带端口的 IPv4/IPv6 回环（`localhost,127.0.0.1,::1`）且禁止 `*` 与 Anthropic 域名豁免；非阻断式巡检可选隐私环境变量（注意：`claude remote-control` 需要保持遥测开启） |
| 第 3 层 | LuLu v4.6.0+ 被动模式 | `disabled=false`、`passiveMode=true`、`passiveModeAction=0`（未命中规则的非 Claude 应用默认放行免弹窗）、`passiveModeRules=0`、`allowLocalHost=false`、`useAllowList=false`；`com.anthropic.claudefordesktop`、`com.anthropic.claudefordesktop.helper` 及（已安装时）`com.anthropic.aibo.macOS` 仅允许 `127.0.0.1:17896` 与 `127.0.0.1:10000`；`com.anthropic.claude-code` 仅允许 `127.0.0.1:17896`；`ShipIt`、`chrome_crashpad_handler` 与 2 条目录兜底纯阻断 `*:*` |
| 第 4 层 | 只读审计与浏览器校验 | `audit_claude_ip.sh` 原生解码 `NSKeyedArchiver` plist、校验本地 PAC（`--pac-file` 或在线 `scutil`）、巡检 `telemetry_env` 与 `stale_versions`、检查 `~/Library/Logs/Claude/main.log`（`[bootPreconnect]` / `ERR_INVALID_HANDLE`）、执行隔离的 `curl -q --noproxy ''` 探针，并搭配 `https://ip.net.coffee/claude/` 复检 |

## 同类工具对比

| 工具 | 适用范围与隔离路线 | 核心定位 | 能否搭配使用？ |
|---|---|---|---|
| `Claude-Gargantua`（本仓库） | macOS 主力（**免虚拟机宿主机原生**：Desktop + Duet + CLI）· iOS 规则层伴生 · Windows CLI 社区实验示例 | Agent Skill 与 Claude Code 插件：直接在 macOS 上做四层 fail-closed 加固、30 秒只读审计与逐层回滚，不开虚拟机也不迁环境 | 核心原生 macOS 护盾 |
| [Lee-xeo/Claude-Cage](https://github.com/Lee-xeo/Claude-Cage) | 跨平台（macOS/Linux/Windows）· **轻量 Debian 13 虚拟机** | 在轻量虚拟机内运行 Claude Code 的隔离沙箱与多账号工作台 | 互补路线：需要跨平台 VM 隔离或多账号虚拟机环境可选 Claude-Cage；希望在 macOS 宿主机不开虚拟机直接运行 Desktop/Duet/CLI 可选 Claude-Gargantua（同时附带 iPhone Shadowrocket 伴生模板与 Windows CLI 社区实验示例） |
| [Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check) | macOS + 基础 Windows | 本地只读体检仪与离线 HTML 报告（27 项关联域名与 IP 检查、WebRTC、LuLu 核验） | 建议搭配：加固后用来复检出口 |
| [cso1z/claude-ip-guard](https://github.com/cso1z/claude-ip-guard) | Claude Code CLI Hook | 仅在 Claude Code CLI 会话启动与提示词提交时查 IP | 可选叠加：不管理 Clash Party 或系统防火墙规则 |

## 官方软件与校验

仅在获得用户明确确认后安装缺失软件：

| 软件 | Homebrew Cask | 官方链接 |
|---|---|---|
| Clash Party（原 Mihomo Party） | `brew install --cask clash-party` | [mihomo-party-org/clash-party releases](https://github.com/mihomo-party-org/clash-party/releases) |
| LuLu 防火墙（Objective-See，v4.6.0+） | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) |
| Claude Desktop | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| Claude Code CLI | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |

真实浏览器出口检测：[ip.net.coffee/claude/](https://ip.net.coffee/claude/)（核验住宅 IP、Trust Score、DNS、WebRTC UDP 与 IPv6）。可选第三方 CLI 诊断：`npx claude-leak-check`（[Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)）。

> [!TIP]
>
> **为何不推荐 Proxifier？** Proxifier 与 Clash Party TUN 模式存在冲突，引入冗余流量拦截与付费许可成本；免费开源的 LuLu v4.6.0+ 被动模式可与 TUN 模式和平共存，按进程干净地执行系统级 Network Extension 规则。

## 常见问题、安全与排错

<details>
<summary>安全护栏与逐层独立回滚</summary>

所有 Agent 工作流均先执行只读 `audit_claude_ip.sh`，任何写入前必须先备份目标文件、展示精确 diff 并获得用户明确确认；LuLu 的 macOS Network Extension 授权始终由用户在“系统设置”中人工点击。每一层均可独立回滚，详见 [SAFETY.zh.md](SAFETY.zh.md)、[skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md) 与 [skills/claude-ip-shield/references/architecture-and-layers.md](skills/claude-ip-shield/references/architecture-and-layers.md)。

</details>

<details>
<summary>LuLu 与 Clash Party PAC 关键坑点（<code>127.0.0.1:10000</code> 与 <code>net::ERR_INVALID_HANDLE</code>）</summary>

当 LuLu 设置 `allowLocalHost: false` 且 Clash Party 使用 macOS 系统 PAC（`http://127.0.0.1:10000/pac`）时，LuLu 会拦截 Chromium/Electron/CFNetwork 拉取本地 PAC 文件，导致 `Claude.app` 退回 `(direct)`（`[bootPreconnect] proxy ... (direct)`），随后命中 LuLu `*:* -> Block` 并永久报 `net::ERR_INVALID_HANDLE`（`errorCode: -5`）。修复方式（不放宽外网权限）：保持 `allowLocalHost: false`、`*:* -> Block` 与 `127.0.0.1:17896 -> Allow`，只给 `Claude`（`com.anthropic.claudefordesktop`）、`Claude Helper`（`com.anthropic.claudefordesktop.helper`）与 `Claude Duet`（`com.anthropic.aibo.macOS`）增加精确规则 `127.0.0.1:10000 -> Allow`。`claude` CLI 直接读取 `~/.claude/settings.json` 中的 `HTTP_PROXY`/`HTTPS_PROXY`，不受 `10000` 端口影响。

</details>

<details>
<summary>macOS 常见诊断差异（<code>lsof</code> root 权限与 <code>.0</code> 结尾 Fake-IP 路由）</summary>

Clash Party TUN 以 `root` 身份运行 `mihomo`，非 root `lsof` 无法看到端口 `17896`，请改用 `netstat -an -p tcp | grep 17896`（`audit_claude_ip.sh` 与 `claude-leak-check` `0.1.3`/`0.2.0` 均采用 `netstat`）。在 macOS 上，`route -n get 198.18.4.0` 与 `route -n get 198.18.4.1`（命中 `utun`）存在判别差异；请结合 `netstat -rn` 与 Clash Party 实时连接日志确认 TUN 路由，并另用 `curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://claude.ai/cdn-cgi/trace` 独立验证专用代理链路。

</details>

<details>
<summary>Claude Code <code>v2.1.358</code> 遥测核验、<code>remote-control</code> 与住宅 IP 隔离说明</summary>

实测分析 macOS 版 Claude Code `v2.1.358` 二进制未发现字面或 XOR-91 编码的 `Asia/Shanghai` 提示词隐写；常规 Datadog、事件上报、GrowthBook、`device_id` 与标准 JS `Intl.DateTimeFormat().resolvedOptions().timeZone` 仍存在，因此将验证与遥测域名（`challenges.cloudflare.com`、`arkoselabs.com`、`datadoghq.com`、`statsig.com`、`statsigapi.net`、`growthbook.io`、`intercom.io`、`intercom.com`）固定在同一出口可避免 IP 拆分关联。若需使用 `claude remote-control`，请保持遥测开启（设置 `DISABLE_TELEMETRY`、`DO_NOT_TRACK` 或 `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` 时会拒绝启动）。请将非 Claude 的 P2P STUN（如 `easytier-core`）及其他 AI 工具（`codeium`、`cline`、`devin`、`grok`、`x.ai`）排除在专用住宅代理组之外。

</details>

<details>
<summary>iPhone Shadowrocket 伴生方案（Claude iOS 与 Claude Duet iOS）</summary>

`Claude-Gargantua` 以 macOS 原生四层防护为主方案，同时提供脱敏的 **iPhone Shadowrocket 伴生方案**（[skills/claude-ip-shield/templates/shadowrocket-iphone.conf](skills/claude-ip-shield/templates/shadowrocket-iphone.conf) 与 [skills/claude-ip-shield/references/iphone-shadowrocket.md](skills/claude-ip-shield/references/iphone-shadowrocket.md)），覆盖 **Claude iOS App** 与 **Claude Duet（`Aibo`）iOS App**（`fallback -> REJECT`、`ipv6 = false`、`block-quic = all-proxy`、`udp-policy-not-supported-behaviour = REJECT`，锁定验证/遥测/Stripe/OAuth/FCM/STUN 并将非 Claude AI 分组隔离）。需注意 iOS 安全边界：iOS 不支持 LuLu 式内核级按应用防火墙（`*:* -> Block`），Shadowrocket 属于规则层 fail-closed 伴生方案，不等同于 macOS 四层防护；建议开启 `Connect On Demand`、关闭 iCloud 专用代理，并在打开 Claude 或 Claude Duet 前先用 Safari 核验 `https://ip.net.coffee/claude/`。

</details>

<details>
<summary>与旧版 <code>claude-ip-shield</code> 路径的向后兼容说明（v1.0–v1.1）</summary>

`Claude-Gargantua` 原名 `wscffaa/claude-ip-shield`。GitHub 会自动重定向旧仓库地址，同时本仓库刻意完整保留 `skills/claude-ip-shield/` 目录结构、`skills/claude-ip-shield/scripts/audit_claude_ip.sh` 入口路径以及 `schemaVersion: 1` JSON 契约，确保既有本地脚本与自动化调用零破坏继续运行。

</details>

## 社区、安全与许可

- 请查阅 [SAFETY.zh.md](SAFETY.zh.md)（运行安全边界与回滚）、[SECURITY.md](SECURITY.md)（私密漏洞报告）、[CHANGELOG.md](CHANGELOG.md)（版本变更）、[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)（社区行为准则）、[CONTRIBUTING.md](https://github.com/wscffaa/Claude-Gargantua/blob/main/CONTRIBUTING.md)（贡献指南），并欢迎前往 [GitHub Discussions](https://github.com/wscffaa/Claude-Gargantua/discussions) 交流。
- 本项目基于 [MIT License](LICENSE) 开源。本仓库仅提供通用配置模板与只读审计工具；使用者须自行遵守相关服务条款与本地网络策略。
