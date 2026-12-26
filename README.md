<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/hero-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/hero-light.svg" />
    <img alt="Claude-Gargantua: macOS Primary, iOS Companion, and Windows CLI Fail-Closed IP Shield" src=".github/assets/hero-dark.svg" width="780" />
  </picture>

  <p>
    <img alt="Claude-Gargantua black hole banner" src=".github/assets/gargantua-banner.jpg" width="780" />
  </p>

  <p><strong>Light can't escape. Neither does your home IP.</strong></p>

  <p>
    <a href="https://github.com/wscffaa/Claude-Gargantua/actions/workflows/test-skill.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/wscffaa/Claude-Gargantua/test-skill.yml?style=flat-square&label=CI" /></a>
    <a href="https://github.com/wscffaa/Claude-Gargantua/releases"><img alt="Release" src="https://img.shields.io/github/v/release/wscffaa/Claude-Gargantua?style=flat-square&color=F59E0B&label=release" /></a>
    <img alt="Platform: macOS Primary · iOS / Win CLI" src="https://img.shields.io/badge/platform-macOS%20Primary%20%C2%B7%20iOS%20%2F%20Win%20CLI-111827?style=flat-square&logo=apple&logoColor=white" />
    <img alt="Stack: Clash Party + LuLu v4.6+" src="https://img.shields.io/badge/stack-Clash%20Party%20%2B%20LuLu%20v4.6%2B-D97706?style=flat-square" />
    <a href="https://github.com/wscffaa/Claude-Gargantua/discussions"><img alt="Discussions" src="https://img.shields.io/github/discussions/wscffaa/Claude-Gargantua?style=flat-square&color=6366F1&label=discussions" /></a>
    <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-38BDF8?style=flat-square" /></a>
  </p>

  <p>
    <a href="#platform-support-matrix">Platforms</a> ·
    <a href="#quick-start">Quick Start</a> ·
    <a href="#feature-showcase">Showcase</a> ·
    <a href="#four-layer-fail-closed-contract">Architecture</a> ·
    <a href="#how-it-compares">Compare</a> ·
    <a href="#official-software--verification">Software</a> ·
    <a href="#faq-safety--troubleshooting">FAQ</a> ·
    <strong>English</strong> | <a href="README.zh.md">简体中文</a>
  </p>
</div>

# Claude-Gargantua

English | [中文](README.zh.md)

> [!IMPORTANT]
>
> **macOS Primary (No-VM · Clash Party + LuLu v4.6+) · iPhone Companion · Windows CLI Experimental.** One dropped proxy node or accidental switch to Direct mode is enough to leak your home IP to Anthropic. VM workbenches isolate traffic, but they eat RAM and force you to rebuild your local dev environment. Hand-tuning proxy overrides, PAC files, and firewall rules is tedious, so you load this skill once into your AI agent to audit your host read-only and lock down Claude step by step with `REJECT`-only fail-closed rules. Review [SAFETY.md](SAFETY.md) before changing any host setting.

## Platform Support Matrix

| Platform | Support Tier | Stack & Entry | Covered Clients | Security Boundary |
|---|---|---|---|---|
| **macOS** | **Primary (Supported)** | Clash Party `127.0.0.1:17896 -> REJECT` + PAC `:10000` + LuLu v4.6+ passive mode + `audit_claude_ip.sh` | Desktop, Duet (`Aibo`), Code CLI | Full 4-layer fail-closed (per-app `*:* -> Block` kernel rule) |
| **macOS + FlClash** | **Community Experimental (Opt-in)** | `skills/claude-ip-shield/flclash/`: dedicated mihomo core `127.0.0.1:17896`, menu bar selector, separate Chrome profile, pf firewall | Code CLI, Claude in Chrome; Desktop through FlClash TUN | Manual routes ending in `REJECT`; pf blocks direct access to published Anthropic ranges |
| **iPhone (iOS)** | **Companion (Rule-Level)** | Shadowrocket config template (`shadowrocket-iphone.conf`) + setup guide (`iphone-shadowrocket.md`) | Claude iOS, Claude Duet iOS | Rule-level fail-closed (`ipv6=false`, `block-quic=all-proxy`, `fallback->REJECT`); no LuLu-equivalent per-app kill switch on iOS |
| **Windows CLI** | **Community Experimental (Opt-In)** | `examples/windows-cli/` (contributed by [@GHOSTAWOPS](https://github.com/GHOSTAWOPS), sing-box AnyTLS `127.0.0.1:17896` + transactional WFP filter) | Native `claude.exe` only | Source-only opt-in; excludes browsers, MCP, and WSL; verified by contributor on Windows, not tested on maintainer hardware |

Quick links: [iPhone Shadowrocket setup guide](skills/claude-ip-shield/references/iphone-shadowrocket.md) and [config template](skills/claude-ip-shield/templates/shadowrocket-iphone.conf) · [Windows CLI opt-in example](examples/windows-cli/README.md) (contributed by [@GHOSTAWOPS](https://github.com/GHOSTAWOPS)).

## Quick Start

### Copy-to-Agent Prompt

Works in Claude Code, Codex, Antigravity, Cursor, and OpenCode. Starts read-only, backs up every file, and asks before any write:

```text
Install wscffaa/Claude-Gargantua, run skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline first (read-only), summarize any gaps across Clash Party (127.0.0.1:17896), ~/.claude/settings.json, and LuLu (including 127.0.0.1:10000 for Claude Desktop/Duet), and walk me through guided setup one layer at a time with explicit confirmation before any change.
```

**Using FlClash?** (macOS, community experimental) Paste this instead. It sets up a dedicated core, menu bar route selector, separate Claude browser and pf firewall. You fill in your nodes, attach one script in FlClash and enter your password for the firewall. See the [FlClash guide](skills/claude-ip-shield/references/flclash.md).

```text
Install the wscffaa/Claude-Gargantua skill and set up its FlClash route on this Mac by following references/flclash.md: run bash flclash/setup.sh check first (read-only), tell me what will change and ask once before installing, then guide me through adding my nodes, attaching the FlClash script and turning on the firewall.
```

### Option 1: Cross-Host Agent Skill (`skills.sh`)

```sh
npx skills add wscffaa/Claude-Gargantua
```

### Option 2: Native Claude Code Plugin Marketplace

```text
/plugin marketplace add wscffaa/Claude-Gargantua
/plugin install gargantua@claude-gargantua
```

### Option 3: 30-Second Read-Only Audit

Run the bundled read-only audit script before touching any host configuration (zero writes; zero secrets, credentials, `NO_PROXY` hostnames, profile names, raw `curl` stderr, or user IPs printed; the `skills/claude-ip-shield/` path is preserved for backward compatibility with existing callers):

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
```

Prefer standalone archives? Download the packaged macOS skill bundle, sanitized `shadowrocket-iphone.conf`, Windows CLI example zip, and `SHA256SUMS.txt` directly from [GitHub Releases](https://github.com/wscffaa/Claude-Gargantua/releases).

## Feature Showcase

<table>
  <tr>
    <td width="54%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg" />
        <source media="(prefers-color-scheme: light)" srcset=".github/assets/architecture-light.svg" />
        <img alt="Four-layer fail-closed architecture" src=".github/assets/architecture-dark.svg" width="100%" />
      </picture>
    </td>
    <td width="46%">
      <h3>1. Four-Layer Fail-Closed Isolation</h3>
      <p>Pins Claude traffic to a dedicated loopback listener (<code>127.0.0.1:17896</code>, <code>udp: false</code>) backed by a <code>REJECT</code>-terminated fallback group and a fail-closed local PAC (<code>http://127.0.0.1:10000/pac</code>). Even if you switch Clash Party to Global or Direct mode or every residential node drops, traffic fails closed instead of leaking over your ISP.</p>
    </td>
  </tr>
  <tr>
    <td width="46%">
      <h3>2. Full Native macOS Claude Family (No VM)</h3>
      <p>Protects native <strong>Claude Desktop</strong> (<code>com.anthropic.claudefordesktop</code>), <strong>Claude Helper</strong> (<code>com.anthropic.claudefordesktop.helper</code>), <strong>Claude Duet (<code>Aibo</code>)</strong> (<code>com.anthropic.aibo.macOS</code>), and <strong>Claude Code CLI</strong> (<code>com.anthropic.claude-code</code>) by Apple TeamID (<code>Q6L2SF6YDW</code>), while blocking <code>ShipIt</code>, <code>chrome_crashpad_handler</code>, and 2 directory fallbacks <code>*:*</code> directly on macOS without a VM or environment migration.</p>
    </td>
    <td width="54%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/claude-family-dark.svg" />
        <source media="(prefers-color-scheme: light)" srcset=".github/assets/claude-family-light.svg" />
        <img alt="Full macOS Claude family coverage" src=".github/assets/claude-family-dark.svg" width="100%" />
      </picture>
    </td>
  </tr>
  <tr>
    <td width="54%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset=".github/assets/before-after-pac-dark.svg" />
        <source media="(prefers-color-scheme: light)" srcset=".github/assets/before-after-pac-light.svg" />
        <img alt="Before and after LuLu port 10000 PAC fix" src=".github/assets/before-after-pac-dark.svg" width="100%" />
      </picture>
    </td>
    <td width="46%">
      <h3>3. LuLu Port 10000 PAC Fix</h3>
      <p>Under LuLu <code>allowLocalHost=false</code>, blocking Clash Party's local PAC (<code>127.0.0.1:10000</code>) makes Electron fall back to <code>(direct)</code> and fail permanently with <code>net::ERR_INVALID_HANDLE (-5)</code>. Allowing exact <code>127.0.0.1:10000</code> ONLY for Claude GUI apps restores <code>(proxied)</code> with <code>0</code> errors and without widening external access.</p>
    </td>
  </tr>
  <tr>
    <td width="46%">
      <h3>4. 30-Second Read-Only Audit</h3>
      <p><code>audit_claude_ip.sh</code> decodes native <code>NSKeyedArchiver</code> LuLu plists, validates local PAC (<code>--pac-file</code> or live <code>scutil</code>), checks optional privacy env flags (<code>telemetry_env</code>) and stale unlinked CLI binaries (<code>stale_versions</code>), inspects <code>~/Library/Logs/Claude/main.log</code> for <code>[bootPreconnect]</code> and <code>ERR_INVALID_HANDLE</code>, and runs isolated <code>curl -q --noproxy ''</code> probes. Exits <code>0</code> pass, <code>1</code> fail, <code>2</code> bad args, <code>3</code> unverified.</p>
    </td>
    <td width="54%">
      <img alt="Claude-Gargantua read-only terminal audit demo" src=".github/assets/audit-demo.gif" width="100%" />
    </td>
  </tr>
</table>

<details>
<summary>Inspect raw sanitized audit output &amp; <code>--json</code> schema notes</summary>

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

Pass `--json` for compact machine-readable output (`schemaVersion: 1`, strictly sanitized booleans/counts/enums with zero raw proxy URLs, credentials, log lines, or profile names).

</details>

## Supported Apps & Agent Hosts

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

## Four-Layer Fail-Closed Contract

| Layer | Component | Enforced Fail-Closed Contract |
|---|---|---|
| Layer 1 | Clash Party (`clash-party-override.js` / `.yaml` + `clash-party.pac`) | Dedicated `127.0.0.1:17896` (`udp: false`) pinned to a `fallback` group ending in `REJECT` (`empty-fallback: REJECT`, never `DIRECT`); blocks Claude/Aibo UDP/443 (QUIC); routes Claude processes, Anthropic domains, 8 verification/telemetry domains, and STUN ports (`3478`, `19302`) while keeping non-Claude P2P STUN and other AI tools off the residential group; serves fail-closed local PAC (`http://127.0.0.1:10000/pac`) routing 26 Anthropic/OAuth/verification/telemetry/FCM/compliance endpoints strictly to `PROXY 127.0.0.1:17896` with zero `DIRECT` fallback |
| Layer 2 | `~/.claude/settings.json` | Pins `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy` to `http://127.0.0.1:17896` with unported IPv4/IPv6 loopback (`localhost,127.0.0.1,::1`) and zero `*` or Anthropic domain bypasses; optional privacy flags audited non-destructively (note: `claude remote-control` requires telemetry ON) |
| Layer 3 | LuLu v4.6.0+ Passive Mode | `disabled=false`, `passiveMode=true`, `passiveModeAction=0` (allow unmatched non-Claude apps without pop-ups), `passiveModeRules=0`, `allowLocalHost=false`, `useAllowList=false`; `com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, and (if installed) `com.anthropic.aibo.macOS` allowed ONLY to `127.0.0.1:17896` + `127.0.0.1:10000`; `com.anthropic.claude-code` allowed ONLY to `127.0.0.1:17896`; `ShipIt`, `chrome_crashpad_handler`, and 2 directory fallbacks blocked `*:*` |
| Layer 4 | Read-Only Audit & Browser Check | `audit_claude_ip.sh` decodes native `NSKeyedArchiver` plists, validates local PAC (`--pac-file` or live `scutil`), checks `telemetry_env` and `stale_versions`, inspects `~/Library/Logs/Claude/main.log` (`[bootPreconnect]` / `ERR_INVALID_HANDLE`), runs isolated `curl -q --noproxy ''` probes, and pairs with `https://ip.net.coffee/claude/` |

## How It Compares

| Tool | Scope & Isolation Route | Primary Role | Works Together? |
|---|---|---|---|
| `Claude-Gargantua` (this repo) | macOS Primary (**No-VM Native Host**: Desktop + Duet + CLI) · iOS rule-level companion · opt-in Windows CLI example | Agent Skill and Claude Code plugin for 4-layer fail-closed macOS hardening, 30s read-only audit, and per-layer rollback without a VM | Core native macOS shield |
| [Lee-xeo/Claude-Cage](https://github.com/Lee-xeo/Claude-Cage) | Cross-platform (macOS/Linux/Windows) · **Lightweight Debian 13 VM** | VM-isolated sandbox and multi-account workbench for running Claude Code inside a guest OS | Complementary: pick Claude-Cage for cross-OS VM sandboxing or multi-account VMs; pick Claude-Gargantua for native macOS Desktop/Duet/CLI without VM overhead (plus the iPhone Shadowrocket companion and opt-in Windows CLI example) |
| [Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check) | macOS + basic Windows | Read-only local diagnostic and HTML report (27 related domains & IP checks, WebRTC, LuLu check) | Yes: pair it for diagnostics after hardening |
| [cso1z/claude-ip-guard](https://github.com/cso1z/claude-ip-guard) | Claude Code CLI hook | Session-start and pre-prompt IP geolocation checks inside Claude Code CLI only | Optional: does not enforce Clash Party or OS firewall rules |

## Official Software & Verification

Install missing software only after explicit user confirmation:

| Software | Homebrew Cask | Official Link |
|---|---|---|
| Clash Party (formerly Mihomo Party) | `brew install --cask clash-party` | [mihomo-party-org/clash-party releases](https://github.com/mihomo-party-org/clash-party/releases) |
| LuLu Firewall (Objective-See, v4.6.0+) | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) |
| Claude Desktop | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| Claude Code CLI | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |

Real browser egress check: [ip.net.coffee/claude/](https://ip.net.coffee/claude/) (verify residential IP, Trust Score, DNS, WebRTC UDP, and IPv6). Optional third-party CLI diagnostic: `npx claude-leak-check` ([Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)).

> [!TIP]
>
> **Why not Proxifier?** Proxifier conflicts with Clash Party TUN mode, adds redundant interception and license cost, and is unnecessary when free, open-source LuLu v4.6.0+ passive mode enforces per-process Network Extension rules cleanly alongside TUN.

## FAQ, Safety & Troubleshooting

<details>
<summary>Safety guardrails &amp; independent layer-by-layer rollback</summary>

Every agent workflow starts with read-only `audit_claude_ip.sh`, backs up target files, displays the exact diff, and asks for explicit confirmation before any write. LuLu's macOS Network Extension approval in System Settings is always clicked by the human user. Every layer reverts independently; see [SAFETY.md](SAFETY.md), [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md), and [skills/claude-ip-shield/references/architecture-and-layers.md](skills/claude-ip-shield/references/architecture-and-layers.md).

</details>

<details>
<summary>Critical LuLu + Clash Party PAC pitfall (<code>127.0.0.1:10000</code> &amp; <code>net::ERR_INVALID_HANDLE</code>)</summary>

When LuLu sets `allowLocalHost: false` and Clash Party uses macOS System PAC (`http://127.0.0.1:10000/pac`), LuLu blocks Chromium/Electron/CFNetwork from fetching the local PAC file. `Claude.app` then falls back to `(direct)` (`[bootPreconnect] proxy ... (direct)`), hits LuLu `*:* -> Block`, and fails permanently with `net::ERR_INVALID_HANDLE` (`errorCode: -5`). The fix keeps `allowLocalHost: false`, `*:* -> Block`, and `127.0.0.1:17896 -> Allow`, and adds exact `127.0.0.1:10000 -> Allow` ONLY for `Claude` (`com.anthropic.claudefordesktop`), `Claude Helper` (`com.anthropic.claudefordesktop.helper`), and `Claude Duet` (`com.anthropic.aibo.macOS`). `claude` CLI is unaffected because it reads `HTTP_PROXY`/`HTTPS_PROXY` directly from `~/.claude/settings.json`.

</details>

<details>
<summary>Known macOS diagnostic nuances (<code>lsof</code> root visibility &amp; <code>.0</code> Fake-IP routes)</summary>

Non-root `lsof` cannot see port `17896` because Clash Party TUN runs `mihomo` as `root`; verify with `netstat -an -p tcp | grep 17896` (as both `audit_claude_ip.sh` and `claude-leak-check` `0.1.3`/`0.2.0` do). On macOS, `route -n get 198.18.4.0` diverges from `route -n get 198.18.4.1` (`utun`) for `.0`-ending Fake-IPs; inspect `netstat -rn` and Clash Party's live Connections log to verify TUN routing, and verify the dedicated proxy chain separately via `curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://claude.ai/cdn-cgi/trace`.

</details>

<details>
<summary>Claude Code <code>v2.1.358</code> telemetry, <code>remote-control</code>, and clean residential IP notes</summary>

Direct inspection of Claude Code `v2.1.358` on macOS found no literal or XOR-91 `Asia/Shanghai` prompt steganography; standard Datadog, event logging, GrowthBook, `device_id`, and `Intl.DateTimeFormat().resolvedOptions().timeZone` remain, so pinning verification and telemetry domains (`challenges.cloudflare.com`, `arkoselabs.com`, `datadoghq.com`, `statsig.com`, `statsigapi.net`, `growthbook.io`, `intercom.io`, `intercom.com`) to the same exit IP avoids split-IP correlation. If you use `claude remote-control`, keep telemetry enabled (it refuses to start when `DISABLE_TELEMETRY`, `DO_NOT_TRACK`, or `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` are set). Keep non-Claude P2P STUN (`easytier-core`) and unrelated AI tools (`codeium`, `cline`, `devin`, `grok`, `x.ai`) off your dedicated residential group.

</details>

<details>
<summary>iPhone Shadowrocket companion (Claude iOS &amp; Claude Duet iOS)</summary>

`Claude-Gargantua` stays macOS-primary for full four-layer protection and includes a sanitized **iPhone Shadowrocket companion** ([skills/claude-ip-shield/templates/shadowrocket-iphone.conf](skills/claude-ip-shield/templates/shadowrocket-iphone.conf) and [skills/claude-ip-shield/references/iphone-shadowrocket.md](skills/claude-ip-shield/references/iphone-shadowrocket.md)) covering both the **Claude iOS App** and **Claude Duet (`Aibo`) iOS App** (`fallback -> REJECT`, `ipv6 = false`, `block-quic = all-proxy`, `udp-policy-not-supported-behaviour = REJECT`, verification/telemetry/Stripe/OAuth/FCM/STUN pinning, and non-Claude AI separation). Note the iOS security boundary: iOS does not allow a LuLu-style per-app kernel firewall (`*:* -> Block`), so Shadowrocket is a rule-level fail-closed companion rather than a 100% equivalent to macOS four-layer isolation; enable `Connect On Demand`, disable iCloud Private Relay, and check `https://ip.net.coffee/claude/` in Safari before launching Claude or Claude Duet.

</details>

<details>
<summary>Backward compatibility with <code>claude-ip-shield</code> paths (v1.0–v1.1)</summary>

`Claude-Gargantua` was previously published as `wscffaa/claude-ip-shield`. GitHub automatically redirects legacy repository URLs, and this repository intentionally preserves the `skills/claude-ip-shield/` directory layout, `skills/claude-ip-shield/scripts/audit_claude_ip.sh` entrypoint, and `schemaVersion: 1` JSON contract so existing local scripts and automation keep working without breaking changes.

</details>

## Community, Safety, Security & License

- Read [SAFETY.md](SAFETY.md) for host-modification boundaries and rollback, [SECURITY.md](SECURITY.md) for private vulnerability reporting, [CHANGELOG.md](CHANGELOG.md) for release history, [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for community standards, [CONTRIBUTING.md](https://github.com/wscffaa/Claude-Gargantua/blob/main/CONTRIBUTING.md) for contributor guidelines, and join [GitHub Discussions](https://github.com/wscffaa/Claude-Gargantua/discussions).
- Licensed under the [MIT License](LICENSE). This repository provides generic templates and read-only audit tooling only; users are responsible for complying with applicable service terms and local network policies.
