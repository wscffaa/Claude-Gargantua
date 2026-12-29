<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/hero-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/hero-light.svg" />
    <img alt="Claude-Gargantua：macOS 主力、iOS 伴生与 Windows CLI Fail-Closed IP 防护" src=".github/assets/hero-dark.svg" width="520" />
  </picture>

  <p>
    <a href="https://github.com/wscffaa/Claude-Gargantua/actions/workflows/test-skill.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/wscffaa/Claude-Gargantua/test-skill.yml?style=flat-square&amp;label=CI" /></a>
    <a href="https://github.com/wscffaa/Claude-Gargantua/releases"><img alt="Release" src="https://img.shields.io/github/v/release/wscffaa/Claude-Gargantua?style=flat-square&amp;color=D97706&amp;label=release" /></a>
    <img alt="Platform: macOS Primary · iOS / Win CLI" src="https://img.shields.io/badge/platform-macOS%20Primary%20%C2%B7%20iOS%20%2F%20Win%20CLI-111827?style=flat-square&amp;logo=apple&amp;logoColor=white" />
    <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-475569?style=flat-square" /></a>
  </p>

  <p>
    <a href="README.md">English</a> | <strong>简体中文</strong>
  </p>

  <h2>连光都逃不出去，真实 IP 也一样。</h2>

  <p>
    在 macOS 上，用同一套四层设计护住 Claude Desktop、Duet（Aibo）和 Code CLI，无需虚拟机——第 1 层在 Clash Party 和 FlClash 中二选一。<br />
    iPhone 可导入 Shadowrocket 规则，Windows 用户可试用社区 CLI 示例。
  </p>

  <h3>
    <a href="#多平台支持矩阵"><ins>支持平台</ins></a> &nbsp;·&nbsp;
    <a href="#快速开始"><ins>快速开始</ins></a> &nbsp;·&nbsp;
    <a href="#工作原理"><ins>工作原理 →</ins></a> &nbsp;·&nbsp;
    <a href="SAFETY.zh.md"><ins>安全边界</ins></a>
  </h3>

  <p>
    <img alt="Claude-Gargantua 黑洞主图" src=".github/assets/gargantua-banner.jpg" width="880" />
  </p>
</div>

---

## 多平台支持矩阵

| 平台 | 支持级别 | 技术栈与入口 | 覆盖客户端 | 安全边界 |
|---|---|---|---|---|
| **macOS** | **主力方案** | 四层防护，代理客户端在 **Clash Party** 和 **FlClash** 中选一个 | Desktop、Duet（`Aibo`）、Code CLI | 节点失效就断网，绝不直连。LuLu 按应用拦截，`pf` 按 Anthropic 公布的网段拦截 |
| **iPhone (iOS)** | **伴生方案（规则层）** | Shadowrocket 模板（`shadowrocket-iphone.conf`）+ 指南（`iphone-shadowrocket.md`） | Claude iOS、Claude Duet iOS | 规则层 fail-closed（`ipv6=false`、`block-quic=all-proxy`、`fallback->REJECT`）；iOS 无 LuLu 同级按应用断网开关 |
| **Windows CLI** | **社区按需选用** | `examples/windows-cli/`（由 [@GHOSTAWOPS](https://github.com/GHOSTAWOPS) 贡献，sing-box AnyTLS `127.0.0.1:17896` + WFP 过滤器） | 仅原生 `claude.exe` | 仅提供源码；不含浏览器、MCP 与 WSL；由贡献者在 Windows 上验证 |

快速入口：[Clash Party + LuLu 指南](skills/claude-ip-shield/references/architecture-and-layers.md) · [FlClash 指南](skills/claude-ip-shield/references/flclash.md) · [iPhone Shadowrocket 指南](skills/claude-ip-shield/references/iphone-shadowrocket.md) · [Windows CLI 示例](examples/windows-cli/README.md)。

从 [v1.3.0](CHANGELOG.md) 起，可在 [GitHub Releases](https://github.com/wscffaa/Claude-Gargantua/releases) 下载 macOS Skill 压缩包、脱敏的 `shadowrocket-iphone.conf`、Windows CLI 示例压缩包和 `SHA256SUMS.txt`。

## 工作原理

macOS 上只有一套四层设计。先选一个代理客户端。选 FlClash 时，再选 Claude Desktop 怎么走到专用端口，防火墙也就随之确定。

| 层级 | 作用 | 选 Clash Party | 选 FlClash |
|---|---|---|---|
| 1. 代理客户端 | 提供 `127.0.0.1:17896`，这是 Claude 唯一的出口。它从不回落到 `DIRECT`，并拒绝 Claude 的 UDP | 用覆写加入监听和规则 | 另起一个官方原版 `mihomo` 核心，再二选一：在 FlClash 里挂中继脚本（TUN），或使用本地 PAC 文件 |
| 2. CLI 设置 | 在 `~/.claude/settings.json` 写入 6 个代理键，把 Claude Code 固定到这个端口 | 相同 | 相同 |
| 3. 防火墙 | 拦下没走代理的直连 | LuLu，按应用拦截 | 走 TUN：`pf`，按网段拦截。走 PAC：LuLu，按应用拦截，`pf` 可选 |
| 4. 审计 | 检查以上设置，不改任何东西，也不用 `sudo` | `audit_claude_ip.sh --client clash-party` | `audit_claude_ip.sh --client flclash` |

### 选 Clash Party 还是 FlClash？

已经在用哪个就选哪个。两个都没用过，建议选 Clash Party：维护者实测过，防火墙拦得也更全。

| | Clash Party | FlClash |
|---|---|---|
| Claude Desktop 怎么走到这个端口 | 本地 PAC 文件 | TUN（使用规则模式，且当前配置挂了中继脚本），或本地 PAC `http://127.0.0.1:10000/pac` |
| 怎么选节点 | 独享主备，详见[探活失败行为](skills/claude-ip-shield/references/local-privacy.zh.md#dedicated-route-admission) | 初始为 `REJECT`。可在菜单栏启用专用备用链，也可以把节点逐个列出，[手动选线](skills/claude-ip-shield/references/flclash.md#choose-routes-by-hand) |
| 防火墙拦什么 | 列出的 Claude 应用在代理之外的所有流量 | 走 TUN：只拦发往 Anthropic 公布网段的直连。走 PAC：与 Clash Party 相同的 LuLu 规则 |
| 是否需要 `sudo` | 不需要，但要在系统设置里批准 LuLu 扩展 | 装 `pf` 规则时需要；走 PAC + LuLu 时 `pf` 可选 |
| 独立浏览器 | 没有 | 可选，一个固定走这个端口的 Chrome 配置 |
| 测试情况 | 维护者在自己的 Mac 上验证过 | **维护者尚未在真机上验证。** 由 [@lucasmen9527](https://github.com/lucasmen9527) 贡献，本人日常使用 PAC + LuLu 方案的定制版；公开 CI 用模拟的节点和系统服务做自动测试 |
| 指南 | [Clash Party + LuLu](skills/claude-ip-shield/references/architecture-and-layers.md) | [FlClash](skills/claude-ip-shield/references/flclash.md) |

> 用 FlClash 时，LuLu 规则要和联网方式对应：走 PAC 必须配置针对 Claude Desktop 的严格规则；走 TUN 则不能用，否则 Desktop 会被直接拦死。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/claude-route-route-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/claude-route-route-light.png" />
    <img alt="Claude Route 菜单：已选线路" src=".github/assets/claude-route-route-light.png" width="320" />
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/claude-route-blocked-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/claude-route-blocked-light.png" />
    <img alt="Claude Route 菜单：已阻断" src=".github/assets/claude-route-blocked-light.png" width="320" />
  </picture>
</p>

`Claude Route.app` 用来给专用核心选线、测速和阻断。图中为示例数据。

<p align="center">
  <img alt="经 17896 端口打开的出口检测页，可定位信息已打码" src=".github/assets/flclash-exit-check.png" width="700" />
</p>

贡献者在自己的 Mac 上，用独立浏览器的代理、DNS 和 WebRTC 设置，经 `17896` 端口打开的出口检测页（2026-12-29）。IP、城市、运营商和 ASN 已打码，设备信息已裁掉。评分来自第三方网站，取决于你的节点，本项目不会提高它。

有些规则匹配的是验证、客服和遥测域名，其他应用也会用到，例如 `challenges.cloudflare.com`、`statsig.com` 和 `intercom.io`。所有应用发往这些域名的 UDP 都会被拒绝。用 FlClash 时，发往这些域名的 TCP 也会走 Claude 线路，线路被阻断时同样连不上。完整域名见两份指南。

网络层控制 Claude 连接到哪里，而不是 Claude 在允许的请求里发送什么：提示词、文件、账号与设备标识、工作目录、Git 上下文和遥测仍可能经由代理发出。`includeGitInstructions` 可以从模型请求中移除 Git 指令和 Git 状态快照。网络层能防什么、不能防什么见[架构指南](skills/claude-ip-shield/references/architecture-and-layers.md#network-layer-boundary)，各项审计检查见[校验清单](skills/claude-ip-shield/references/verification-and-false-positives.md)。

<table>
<tr>
<td width="46%" valign="middle">

### 四层 Fail-Closed 隔离

节点掉线或切换节点时，Claude 会直接断网，不会退回你的家庭宽带。

[Clash Party 指南 →](skills/claude-ip-shield/references/architecture-and-layers.md) · [FlClash 指南 →](skills/claude-ip-shield/references/flclash.md)

</td>
<td width="54%">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/architecture-light.svg" />
    <img alt="四层 fail-closed 防护架构" src=".github/assets/architecture-dark.svg" width="100%" />
  </picture>
</td>
</tr>
<tr>
<td width="46%" valign="middle">

### 原生覆盖 macOS Claude 全家桶

搭配 LuLu 时，按 Apple TeamID（`Q6L2SF6YDW`）管住 Claude Desktop、Claude Helper、Claude Duet（`Aibo`）与 Claude Code CLI，同时对 `ShipIt`、`chrome_crashpad_handler` 与两条目录兜底执行 `*:*` 阻断。使用 Clash Party PAC 时，给 GUI 应用单独放行 `127.0.0.1:10000` 可避免 `net::ERR_INVALID_HANDLE (-5)`。

[LuLu 规则清单 →](skills/claude-ip-shield/templates/lulu-rules.template.json) · [排错与回滚 →](skills/claude-ip-shield/references/rollback-and-troubleshooting.md)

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
<td width="46%" valign="middle">

### 30 秒只读审计

`audit_claude_ip.sh` 会认出你用的客户端，只检查它需要的项目。不用 `sudo` 就看不到的内容，例如 `pf` 规则和 FlClash 当前的模式，会标为 `unverified`，不会算作通过。

[校验清单 →](skills/claude-ip-shield/references/verification-and-false-positives.md)

</td>
<td width="54%">
  <img alt="Claude-Gargantua 只读终端审计演示" src=".github/assets/audit-demo.gif" width="100%" />
</td>
</tr>
</table>

<h3 align="center">macOS 应用与 Agent 宿主</h3>

<p align="center">
  <kbd>Clash Party</kbd> &nbsp;
  <kbd>FlClash</kbd> &nbsp;
  <kbd>LuLu / pf</kbd> &nbsp;
  <kbd>Claude Desktop</kbd> &nbsp;
  <kbd>Claude Duet (Aibo)</kbd> &nbsp;
  <kbd>Claude Code CLI</kbd>
</p>

<p align="center">
  <kbd>Claude Code</kbd> &nbsp;
  <kbd>Codex</kbd> &nbsp;
  <kbd>Antigravity</kbd> &nbsp;
  <kbd>Cursor</kbd> &nbsp;
  <kbd>OpenCode</kbd>
</p>

---

将通用端口与 Claude 专用口分开，并核对官方隐私设置。见[双监听迁移](skills/claude-ip-shield/references/local-privacy.zh.md#dual-listener-migration)与[网页端三项隐私设置](skills/claude-ip-shield/references/local-privacy.zh.md#three-web-privacy-controls)。

只读审计在解压资源路径和 `Contents/Resources/app.asar` 目录索引中查找 `umber-finch.bin`，无需解包或修改应用。见 [Desktop 应用包检查](skills/claude-ip-shield/references/local-privacy.zh.md#preserve-the-official-macos-app)。


## 快速开始

请先读 [SAFETY.zh.md](SAFETY.zh.md)，里面列出了安装可能改动的每个文件。

### 1. 安装 Skill

支持的 Agent 宿主都可以用：

```sh
npx skills add wscffaa/Claude-Gargantua
```

也可以装成 Claude Code 插件：

```text
/plugin marketplace add wscffaa/Claude-Gargantua
/plugin install gargantua@claude-gargantua
```

### 2. 先审计，再安装

让 Agent 帮你配置 Claude IP 防护，或者直接粘贴下面的提示词。它会先做只读审计，判断不出你用哪个客户端时才问你；改动前先备份，每次改动都征得你同意。

<details>
<summary>复制给 AI Agent 的引导提示词</summary>

```text
Install wscffaa/Claude-Gargantua, run skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline first (read-only), detect whether this Mac uses Clash Party or FlClash (ask me only if both or neither are installed, and pass --client explicitly afterward when both are installed or after switching), summarize gaps across Layer 1 (127.0.0.1:17896), Layer 2 (~/.claude/settings.json), and Layer 3 (LuLu for Clash Party or pf for FlClash), and walk me through setup with explicit confirmation before any change.
```

</details>

想自己跑审计，就克隆本仓库后执行：

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
```

想手动安装，请按 [Clash Party](skills/claude-ip-shield/references/architecture-and-layers.md) 或 [FlClash](skills/claude-ip-shield/references/flclash.md) 的指南操作。

### 3. 验证

去掉 `--offline` 再跑一次审计，并用 `--client clash-party` 或 `--client flclash` 指明客户端。然后用走 Claude 线路的浏览器打开 [ip.net.coffee/claude](https://ip.net.coffee/claude/)。用 FlClash 时请用 `Claude Browser.app`，因为日常浏览器走的是另一个出口。最后让线路不可用，确认 Claude 确实连不上。完整步骤见[校验清单](skills/claude-ip-shield/references/verification-and-false-positives.md)。

### 4. 撤销

每一层都可以单独撤掉，步骤见 [Clash Party](skills/claude-ip-shield/references/rollback-and-troubleshooting.md) 或 [FlClash](skills/claude-ip-shield/references/flclash.md#roll-back) 的回滚说明。

<details>
<summary>脱敏输出样例与 <code>--json</code> 格式</summary>

```text
claude-ip-shield audit (client=clash-party, reason=clash_party_app_present, port=17896, pacPort=10000, offline=true)
  [PASS      ] software: All core applications detected (client=clash-party, reason=clash_party_app_present)
  [PASS      ] listener: Dedicated loopback listener active on 127.0.0.1:17896
  [PASS      ] settings: All 4 proxy keys pinned to loopback port 17896 with safe IPv4/IPv6 loopback NO_PROXY
  [PASS      ] hosts_file: Hosts file has no Claude-related domain rewrites (2 hostname entries scanned)
  [PASS      ] lulu_preferences: LuLu active passive mode verified (disabled=false, passiveMode=true, action=0, rules=0, allowLocalHost=false, useAllowList=false)
  [UNVERIFIED] lulu_rules: LuLu rules plist requires root to read; verify the 5 Anthropic Q6L2SF6YDW rules and 2 block-only directory fallbacks in LuLu UI
  [SKIP      ] pac: Skipped live PAC check in --offline mode (pass --pac-file to audit a local PAC file)
  [SKIP      ] claude_desktop_log: Claude Desktop main.log not found; skipped log health check
  [PASS      ] telemetry_env: All 8/8 recommended privacy/telemetry env flags enabled in settings.json
  [PASS      ] anthropic_base_url: ANTHROPIC_BASE_URL not set in settings env or shell environment
  [PASS      ] stale_versions: No stale Claude Code binaries found in versions directory
  [SKIP      ] probe_claude_trace: Skipped in --offline mode
  [SKIP      ] probe_anthropic_api: Skipped in --offline mode
  [SKIP      ] probe_siftscience: Skipped in --offline mode
Overall: UNVERIFIED (pass=8 warn=0 unverified=1 fail=0 skip=5)
```

传入 `--json` 可输出紧凑结构化 JSON（`schemaVersion: 1`，含 `client` 与 `clientReason`）。退出码：`0` 通过、`1` 失败、`2` 参数错误、`3` 待人工核验。

</details>

## 依赖与校验

| 软件 | 适用客户端 | 安装方式 | 官方链接 |
|---|---|---|---|
| Claude Desktop | 两者都要 | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| Claude Code CLI | 两者都要 | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |
| Clash Party | Clash Party | `brew install --cask clash-party` | [mihomo-party-org/clash-party](https://github.com/mihomo-party-org/clash-party/releases) |
| LuLu 防火墙（v4.6.0+） | Clash Party，或走 PAC 的 FlClash | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) |
| FlClash | FlClash | 下载安装包 | [chen08209/FlClash](https://github.com/chen08209/FlClash/releases) |
| `mihomo` 与 Xcode CLT（`swiftc`） | FlClash | `brew install mihomo` / `xcode-select --install` | [MetaCubeX/mihomo](https://github.com/MetaCubeX/mihomo) |

可选的第三方诊断工具：`npx claude-leak-check`（[Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)）。

## 同类工具对比

| 工具 | 适用范围与隔离路线 | 核心定位 | 能否搭配使用？ |
|---|---|---|---|
| `Claude-Gargantua`（本仓库） | macOS 主力（Clash Party 或 FlClash，免虚拟机）· iOS 规则层伴生 · Windows CLI 社区示例 | 四层 fail-closed 加固、30 秒只读审计与逐层回滚 | 核心原生 macOS 护盾 |
| [Lee-xeo/Claude-Cage](https://github.com/Lee-xeo/Claude-Cage) | 跨平台（macOS/Linux/Windows）· Debian 13 虚拟机 | 虚拟机隔离沙箱与多账号工作台 | 互补：需要 VM 隔离选 Claude-Cage，macOS 原生免虚拟机选本仓库 |
| [Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check) | macOS + 基础 Windows | 本地只读诊断与 HTML 报告 | 可以：加固后用于复检出口 |
| [cso1z/claude-ip-guard](https://github.com/cso1z/claude-ip-guard) | Claude Code CLI Hook | 会话启动和提交提示词前查 IP | 可选：不管理代理或系统防火墙 |

---

## 常见问题与排错

<details>
<summary>在 Clash Party 与 FlClash 之间切换</summary>

`127.0.0.1:17896` 只能由一个程序占用，而且要等所有 Claude 应用都退出后才能撤旧防护。两个方向的顺序一样：

1. 退出 Claude Desktop、Duet 和所有 Claude Code 会话。
2. 准备好新客户端的配置。
3. 停掉旧客户端的部分，再运行 `bash skills/claude-ip-shield/flclash/setup.sh check`，确认端口已经空出来。
   - **从 Clash Party 换走：** 关闭它的 `17896` 监听和 PAC，如果要走 TUN，还要停用针对 Claude Desktop 的严格 LuLu 规则。
   - **从 FlClash 的 PAC 路径换走：** 在 macOS 上关闭每个已配置网络服务的「自动代理配置」。先运行 `bash skills/claude-ip-shield/flclash/setup.sh pac-remove`，再运行 `bash skills/claude-ip-shield/flclash/setup.sh uninstall`。最后移除 Claude 的 LuLu 规则，并按需移除 `pf` 规则。
   - **从 FlClash 的 TUN 路径换走：** 运行 `bash skills/claude-ip-shield/flclash/setup.sh uninstall`，解绑中继脚本，并按需移除 `pf` 规则。
4. 配好新客户端，用 `--client` 指明客户端再跑一次审计。
5. 审计没有失败项、手动检查也通过后，再打开 Claude 应用。中途有一步失败，就先别打开。

</details>

<details>
<summary>LuLu 与 Clash Party PAC 坑点（<code>127.0.0.1:10000</code> 与 <code>net::ERR_INVALID_HANDLE</code>）</summary>

使用 Clash Party 时，LuLu 开启 `allowLocalHost: false` 会拦住本地 PAC（`http://127.0.0.1:10000/pac`），导致 `Claude.app` 退回 `(direct)` 后撞上 `*:* -> Block` 并报 `net::ERR_INVALID_HANDLE (-5)`。保持 `allowLocalHost: false`、`*:* -> Block` 和 `127.0.0.1:17896 -> Allow`，只给 `com.anthropic.claudefordesktop`、`com.anthropic.claudefordesktop.helper` 与 `com.anthropic.aibo.macOS` 放行精确 `127.0.0.1:10000`。详见[前后对比图](.github/assets/before-after-pac-dark.svg)与[排错指南](skills/claude-ip-shield/references/rollback-and-troubleshooting.md)。

</details>

<details>
<summary>安全护栏、诊断细节与 <code>claude remote-control</code></summary>

所有流程都从只读 `audit_claude_ip.sh` 开始，写前先备份并征得确认；LuLu 的系统扩展始终由人工批准。Clash Party 的 `mihomo` 以 `root` 运行，非 root `lsof` 看不到 `17896`，请改用 `netstat -an -p tcp | grep 17896`。需要用 `claude remote-control` 时，关闭非必要流量或功能开关的变量（`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`、`CLAUDE_CODE_DISABLE_FEATURE_FLAGS`、`DISABLE_GROWTHBOOK`）以及非 Anthropic 的 `ANTHROPIC_BASE_URL` 会让它不可用；`DISABLE_TELEMETRY`/`DO_NOT_TRACK` 的版本与 Trusted Devices 条件见 [remote-control 说明](skills/claude-ip-shield/references/architecture-and-layers.md#claude-remote-control-trade-off)。详见 [SAFETY.zh.md](SAFETY.zh.md)。

</details>

<details>
<summary>iPhone Shadowrocket 伴生方案与旧路径兼容</summary>

iOS 端提供 [shadowrocket-iphone.conf](skills/claude-ip-shield/templates/shadowrocket-iphone.conf) 与 [iphone-shadowrocket.md](skills/claude-ip-shield/references/iphone-shadowrocket.md)，覆盖 Claude iOS 与 Claude Duet iOS（规则层防护，iOS 没有 LuLu 同级按应用防火墙）。为兼容旧版 `claude-ip-shield` 调用方，`skills/claude-ip-shield/`、`scripts/audit_claude_ip.sh` 和 `schemaVersion: 1` 均保持不变。

</details>

---

## 社区与支持

- 运行边界与回滚：[SAFETY.zh.md](SAFETY.zh.md)
- 私密漏洞报告：[SECURITY.md](SECURITY.md)
- 版本变更：[CHANGELOG.md](CHANGELOG.md)
- 参与贡献与讨论：[CONTRIBUTING.md](https://github.com/wscffaa/Claude-Gargantua/blob/main/CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [GitHub Discussions](https://github.com/wscffaa/Claude-Gargantua/discussions)

## 许可

[MIT](LICENSE)

本仓库提供通用配置模板、只读审计工具以及可选的 FlClash 安装与防火墙脚本；使用者须自行遵守相关服务条款与本地网络策略。
