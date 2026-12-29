<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/hero-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/hero-light.svg" />
    <img alt="Claude-Gargantua: macOS Primary, iOS Companion, and Windows CLI Fail-Closed IP Shield" src=".github/assets/hero-dark.svg" width="520" />
  </picture>

  <p>
    <a href="https://github.com/wscffaa/Claude-Gargantua/actions/workflows/test-skill.yml?query=branch%3Amain"><img alt="CI on main" src="https://img.shields.io/github/actions/workflow/status/wscffaa/Claude-Gargantua/test-skill.yml?branch=main&amp;style=flat-square&amp;label=CI" /></a>
    <a href="https://github.com/wscffaa/Claude-Gargantua/releases"><img alt="Release" src="https://img.shields.io/github/v/release/wscffaa/Claude-Gargantua?style=flat-square&amp;color=D97706&amp;label=release" /></a>
    <img alt="Platform: macOS Primary · iOS / Win CLI" src="https://img.shields.io/badge/platform-macOS%20Primary%20%C2%B7%20iOS%20%2F%20Win%20CLI-111827?style=flat-square&amp;logo=apple&amp;logoColor=white" />
    <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-475569?style=flat-square" /></a>
  </p>

  <p>
    <strong>English</strong> | <a href="README.zh.md">简体中文</a>
  </p>

  <h2>Check how Claude connects on your Mac</h2>

  <p>
    Review local routing, CLI settings and firewall rules for Claude Desktop, Duet (Aibo) and Code CLI with Clash Party or FlClash.<br />
    iPhone users can import Shadowrocket rules. Windows users can try the community CLI example.
  </p>

  <h3>
    <a href="#platform-support-matrix"><ins>Platforms</ins></a> &nbsp;·&nbsp;
    <a href="#quick-start"><ins>Quick Start</ins></a> &nbsp;·&nbsp;
    <a href="#how-it-works"><ins>How it works →</ins></a> &nbsp;·&nbsp;
    <a href="SAFETY.md"><ins>Safety</ins></a>
  </h3>

  <p>
    <img alt="Claude-Gargantua black hole banner" src=".github/assets/gargantua-banner.jpg" width="880" />
  </p>
</div>

---

## Platform Support Matrix

| Platform | Support Tier | Stack & Entry | Covered Clients | Security Boundary |
|---|---|---|---|---|
| **macOS** | **Primary** | Four layers, with **Clash Party** or **FlClash** as the proxy client | Desktop, Duet (`Aibo`), Code CLI | The rules aim to block direct fallback. LuLu targets listed apps and `pf` blocks Anthropic's published address ranges |
| **iPhone (iOS)** | **Companion (Rule-Level)** | Shadowrocket template (`shadowrocket-iphone.conf`) + guide (`iphone-shadowrocket.md`) | Claude iOS, Claude Duet iOS | Rule-level fail-closed (`ipv6=false`, `block-quic=all-proxy`, `fallback->REJECT`); no LuLu-equivalent per-app kill switch on iOS |
| **Windows CLI** | **Community Opt-In** | `examples/windows-cli/` (contributed by [@GHOSTAWOPS](https://github.com/GHOSTAWOPS), sing-box AnyTLS `127.0.0.1:17896` + WFP filter) | Native `claude.exe` only | Source-only; excludes browsers, MCP, and WSL; verified by contributor on Windows |

Quick links: [Clash Party + LuLu guide](skills/claude-ip-shield/references/architecture-and-layers.md) · [FlClash guide](skills/claude-ip-shield/references/flclash.md) · [iPhone Shadowrocket guide](skills/claude-ip-shield/references/iphone-shadowrocket.md) · [Windows CLI example](examples/windows-cli/README.md).

Starting with [v1.3.0](CHANGELOG.md), each release on [GitHub Releases](https://github.com/wscffaa/Claude-Gargantua/releases) ships the macOS skill archive, sanitized `shadowrocket-iphone.conf`, Windows CLI example ZIP, and `SHA256SUMS.txt`.

## How It Works

The macOS setup has four layers. Choose a proxy client and match the firewall to the way Desktop connects.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/architecture-light.svg" />
    <img alt="Claude Desktop, Duet and Code CLI on macOS. The audit checks the local listener, CLI settings and applicable LuLu rules once. Review warnings and gaps after each change." src=".github/assets/architecture-light.svg" width="520" />
  </picture>
</p>

**Read the individual checks.** `--offline` skips live probes. Even a `pass` can include `warn` or `skip`. An `unverified` item still needs evidence. A single audit cannot provide continuous protection. Recheck after changing clients, settings or networks.

| Layer | What it does | With Clash Party | With FlClash |
|---|---|---|---|
| 1. Proxy client | Provides the dedicated `127.0.0.1:17896` listener. The templates reject matched UDP and exclude `DIRECT` from the dedicated group | Listener and rules added by an override | Separate, unmodified `mihomo` core, plus either a relay script in FlClash (TUN) or a local PAC file |
| 2. CLI settings | Pins Claude Code to that port with 6 proxy keys in `~/.claude/settings.json` | Same | Same |
| 3. Firewall | Blocks direct connections that miss the proxy | LuLu, per app | With TUN: `pf`, per address range. With PAC: LuLu, per app, and `pf` is optional |
| 4. Audit | Checks the setup without changing anything or using `sudo` | `audit_claude_ip.sh --client clash-party` | `audit_claude_ip.sh --client flclash` |

### Clash Party or FlClash?

Keep the client you already use. If you use neither, take Clash Party: the maintainer has tested it, and its firewall covers more.

| | Clash Party | FlClash |
|---|---|---|
| How Claude Desktop reaches the port | Local PAC file | TUN in rule mode with the relay script attached to the active profile, or the local PAC at `http://127.0.0.1:10000/pac` |
| Choosing a node | Dedicated primary and backup with [probe failure behavior](skills/claude-ip-shield/references/local-privacy.md#dedicated-route-admission) | Starts at `REJECT`. From the menu bar, enable dedicated failover, or list your nodes separately and [pick each one by hand](skills/claude-ip-shield/references/flclash.md#choose-routes-by-hand) |
| What the firewall blocks | Connections outside the allowlist for apps covered by LuLu rules | With TUN: direct traffic to Anthropic's published address ranges only. With PAC: the same LuLu rules as Clash Party |
| `sudo` | Not needed; you approve the LuLu extension in System Settings | Needed for the `pf` rules, which are optional with PAC and LuLu |
| Separate browser | Not included | Optional Chrome profile fixed to the port |
| Tested | On the maintainer's Macs | **Not tested on real hardware by the maintainer.** Contributed by [@lucasmen9527](https://github.com/lucasmen9527), who uses a customized version of the PAC and LuLu setup daily; public CI tests it with simulated nodes and system services |
| Guide | [Clash Party + LuLu](skills/claude-ip-shield/references/architecture-and-layers.md) | [FlClash](skills/claude-ip-shield/references/flclash.md) |

> With FlClash, match the LuLu rules to the path. The strict rules for Claude Desktop are required with PAC, and they block Desktop with TUN.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/claude-route-route-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/claude-route-route-light.png" />
    <img alt="Claude Route menu with a route selected" src=".github/assets/claude-route-route-light.png" width="320" />
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/claude-route-blocked-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/claude-route-blocked-light.png" />
    <img alt="Claude Route menu while Claude is blocked" src=".github/assets/claude-route-blocked-light.png" width="320" />
  </picture>
</p>

`Claude Route.app` selects, measures, and blocks routes for the dedicated core. These images use sample data.

<p align="center">
  <img alt="Exit check opened through port 17896, with identifying details masked" src=".github/assets/flclash-exit-check.png" width="700" />
</p>

An exit check opened through port `17896` with the separate browser's proxy, DNS, and WebRTC settings on the contributor's Mac (2026-12-29). IP addresses, city, provider, and ASN are masked, and the device section is cropped out. The score comes from a third-party site and depends on your node. This project does not improve it.

Some rules match verification, support, and telemetry domains that other apps use too, such as `challenges.cloudflare.com`, `statsig.com`, and `intercom.io`. UDP to those domains is rejected for every app. With FlClash, TCP to them also goes through the Claude route, so it fails while that route is blocked. The guides list all domains.

The network layer controls where Claude connects, not what Claude sends inside an allowed request: prompts, files, account and device identifiers, working directory, git context, and telemetry can still go through the proxy. `includeGitInstructions` can remove git instructions and the git status snapshot from model requests. See the [architecture guide](skills/claude-ip-shield/references/architecture-and-layers.md#network-layer-boundary) for what the network layer can and cannot protect, and the [verification guide](skills/claude-ip-shield/references/verification-and-false-positives.md) for the audit checks.

<table>
<tr>
<td width="46%" valign="middle">

### Native macOS Claude family

With LuLu, rules cover Claude Desktop, Claude Helper, Claude Duet (`Aibo`), and Claude Code CLI by Apple TeamID (`Q6L2SF6YDW`), while blocking `ShipIt`, `chrome_crashpad_handler`, and two directory fallbacks `*:*`. With Clash Party PAC, allowing exact `127.0.0.1:10000` for GUI apps prevents `net::ERR_INVALID_HANDLE (-5)`.

[LuLu rule spec →](skills/claude-ip-shield/templates/lulu-rules.template.json) · [Troubleshooting →](skills/claude-ip-shield/references/rollback-and-troubleshooting.md)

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
<td width="46%" valign="middle">

### Reading an audit result

This earlier demo ends with `unverified` because the audit could not read the LuLu rules. Check those rules in the LuLu UI. With FlClash, verify the active mode and any applicable `pf` rules separately.

[Verification guide →](skills/claude-ip-shield/references/verification-and-false-positives.md) · [Static frame](.github/assets/audit-demo.png)

</td>
<td width="54%">
  <picture>
    <source media="(prefers-reduced-motion: no-preference)" srcset=".github/assets/audit-demo.gif" />
    <img alt="Example offline audit. LuLu rules unverified, live probes skipped, exit code 3." src=".github/assets/audit-demo.png" width="100%" />
  </picture>
</td>
</tr>
</table>

<h3 align="center">macOS apps and agent hosts</h3>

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

Keep the general port separate from the Claude listener and review the first-party privacy controls. See [dual-listener migration](skills/claude-ip-shield/references/local-privacy.md#dual-listener-migration) and [the three web privacy controls](skills/claude-ip-shield/references/local-privacy.md#three-web-privacy-controls).

The read-only audit checks for `umber-finch.bin` in extracted resource paths and the `Contents/Resources/app.asar` directory index without unpacking or modifying the app. See [the Desktop bundle check](skills/claude-ip-shield/references/local-privacy.md#preserve-the-official-macos-app).


## Quick Start

Read [SAFETY.md](SAFETY.md) first. Use only systems and networks you are authorized to manage. Respect service access rules. Review each change and its rollback before approving it.

### 1. Install the skill

For any supported agent host:

```sh
npx skills add wscffaa/Claude-Gargantua
```

Or as a Claude Code plugin:

```text
/plugin marketplace add wscffaa/Claude-Gargantua
/plugin install gargantua@claude-gargantua
```

### 2. Audit, then set up

The prompt below starts with a plan. Keep local reports private and approve installation, probes and configuration changes separately.

<details>
<summary>Copy-to-Agent guided setup prompt</summary>

```text
Review wscffaa/Claude-Gargantua and SAFETY.md with me. Ask before installing or inspecting local files. Start with the read-only offline audit (skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline). Confirm the client and Desktop path if unclear. Summarize only check names and statuses, including skipped and unverified items. Explain any proposed changes to the listener, CLI settings and firewall, with backups and rollback. Wait for separate approval before each change or online probe.
```

</details>

To run the audit yourself from a clone of this repository:

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
```

To set up by hand, follow the guide for [Clash Party](skills/claude-ip-shield/references/architecture-and-layers.md) or [FlClash](skills/claude-ip-shield/references/flclash.md).

### 3. Verify

Review the offline results first. Without `--offline`, the audit can fetch a PAC file and contact external services. Only run those checks with permission, in an isolated test environment. Select the intended client explicitly and follow the [verification guide](skills/claude-ip-shield/references/verification-and-false-positives.md). Stop if a required check fails or remains unverified.

### 4. Undo

Quit affected apps first and review any shared settings. See the rollback steps for [Clash Party](skills/claude-ip-shield/references/rollback-and-troubleshooting.md) or [FlClash](skills/claude-ip-shield/references/flclash.md#roll-back).

<details>
<summary>Sanitized audit output &amp; <code>--json</code> schema</summary>

Illustrative excerpt from an offline run. Check names and counts depend on the client and local files.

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
```

Pass `--json` for compact machine-readable output (`schemaVersion: 1`, includes `client` and `clientReason`). Exit codes: `0` pass, `1` fail, `2` bad args, `3` unverified.

</details>

## Dependencies & Verification

| Software | Needed For | Install | Official Link |
|---|---|---|---|
| Claude Desktop | Both | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| Claude Code CLI | Both | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |
| Clash Party | Clash Party | `brew install --cask clash-party` | [mihomo-party-org/clash-party](https://github.com/mihomo-party-org/clash-party/releases) |
| LuLu Firewall (v4.6.0+) | Clash Party, or FlClash with PAC | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) |
| FlClash | FlClash | Download release | [concord-net/FlClash](https://github.com/concord-net/FlClash/releases) |
| `mihomo` + Xcode CLT (`swiftc`) | FlClash | `brew install mihomo` / `xcode-select --install` | [MetaCubeX/mihomo](https://github.com/MetaCubeX/mihomo) |

Optional third-party diagnostic: `npx claude-leak-check` ([Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)).

## How It Compares

| Tool | Scope & Isolation Route | Primary Role | Works Together? |
|---|---|---|---|
| `Claude-Gargantua` (this repo) | macOS Primary (Clash Party or FlClash, No-VM) · iOS rule-level companion · opt-in Windows CLI example | 4-layer fail-closed hardening, read-only audit, and per-layer rollback without a VM | Core native macOS shield |
| [Lee-xeo/Claude-Cage](https://github.com/Lee-xeo/Claude-Cage) | Cross-platform (macOS/Linux/Windows) · Debian 13 VM | VM-isolated sandbox and multi-account workbench | Complementary: pick Claude-Cage for VM sandboxing, or Claude-Gargantua for native macOS without VM overhead |
| [Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check) | macOS + basic Windows | Read-only local diagnostic and HTML report | Yes: pair it after hardening |
| [cso1z/claude-ip-guard](https://github.com/cso1z/claude-ip-guard) | Claude Code CLI hook | Session-start and pre-prompt IP geolocation checks | Optional: does not enforce proxy or OS firewall rules |

---

## FAQ & Troubleshooting

<details>
<summary>Switching between Clash Party and FlClash</summary>

Only one program can own `127.0.0.1:17896`, and the old protection must stay up until every Claude app is closed. The order is the same in both directions:

1. Quit Claude Desktop, Duet, and every Claude Code session.
2. Prepare the new client's configuration.
3. Stop the old client's part, then run `bash skills/claude-ip-shield/flclash/setup.sh check` to confirm that the port is free.
   - **Leaving Clash Party:** turn off its `17896` listener and PAC, and, if you will use TUN, disable the strict LuLu rules for Claude Desktop.
   - **Leaving FlClash with PAC:** turn off Automatic Proxy Configuration on each configured macOS network service. Run `bash skills/claude-ip-shield/flclash/setup.sh pac-remove`, then `bash skills/claude-ip-shield/flclash/setup.sh uninstall`. Remove the Claude LuLu rules last and remove the `pf` rules if you no longer need them.
   - **Leaving FlClash with TUN:** run `bash skills/claude-ip-shield/flclash/setup.sh uninstall`, detach the relay script, and remove the `pf` rules if you no longer need them.
4. Set up the new client and run the audit with `--client`.
5. Reopen the Claude apps once the audit reports no failures and the manual checks pass. If a step fails, keep them closed.

</details>

<details>
<summary>LuLu + Clash Party PAC pitfall (<code>127.0.0.1:10000</code> &amp; <code>net::ERR_INVALID_HANDLE</code>)</summary>

Under Clash Party, setting LuLu `allowLocalHost: false` blocks Chromium/Electron/CFNetwork from fetching `http://127.0.0.1:10000/pac`. `Claude.app` then falls back to `(direct)`, hits `*:* -> Block`, and fails with `net::ERR_INVALID_HANDLE (-5)`. Keep `allowLocalHost: false`, `*:* -> Block`, and `127.0.0.1:17896 -> Allow`, and add exact `127.0.0.1:10000 -> Allow` only for `com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, and `com.anthropic.aibo.macOS`. See [before/after diagram](.github/assets/before-after-pac-dark.svg) and [troubleshooting](skills/claude-ip-shield/references/rollback-and-troubleshooting.md).

</details>

<details>
<summary>Safety guardrails, diagnostics &amp; <code>claude remote-control</code></summary>

Start with the read-only audit, back up your settings and review each change before applying it. Approve the LuLu network extension yourself. On macOS, non-root `lsof` cannot see `root`-owned Clash Party `mihomo` on `17896`; use `netstat -an -p tcp | grep 17896`. If you use `claude remote-control`, variables that disable nonessential traffic or feature flags (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `CLAUDE_CODE_DISABLE_FEATURE_FLAGS`, `DISABLE_GROWTHBOOK`) and a non-Anthropic `ANTHROPIC_BASE_URL` make it unavailable; see the [remote-control trade-off](skills/claude-ip-shield/references/architecture-and-layers.md#claude-remote-control-trade-off) for `DISABLE_TELEMETRY`/`DO_NOT_TRACK` versions and Trusted Devices. See [SAFETY.md](SAFETY.md).

</details>

<details>
<summary>iPhone Shadowrocket companion &amp; backward compatibility</summary>

For iOS, [shadowrocket-iphone.conf](skills/claude-ip-shield/templates/shadowrocket-iphone.conf) and [iphone-shadowrocket.md](skills/claude-ip-shield/references/iphone-shadowrocket.md) cover Claude iOS and Claude Duet iOS at rule level (iOS has no LuLu-equivalent per-app firewall). `skills/claude-ip-shield/`, `scripts/audit_claude_ip.sh`, and `schemaVersion: 1` stay preserved for compatibility with older `claude-ip-shield` callers.

</details>

---

## Community & Support

- Operational boundaries and rollback: [SAFETY.md](SAFETY.md)
- Suspected vulnerability? Follow [SECURITY.md](SECURITY.md) before sharing details.
- Release history: [CHANGELOG.md](CHANGELOG.md)
- Contributing & community: [CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [GitHub Discussions](https://github.com/wscffaa/Claude-Gargantua/discussions)

## License

[MIT](LICENSE) · [Third-party notices and media credits](THIRD_PARTY_NOTICES.md)

This repository provides configuration templates, read-only audit tooling, and optional FlClash install/firewall scripts; users are responsible for complying with applicable service terms and local network policies.
