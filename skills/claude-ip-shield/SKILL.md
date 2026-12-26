---
name: claude-ip-shield
description: Claude-Gargantua (macOS Only · No-VM): harden and audit four-layer fail-closed IP leak protection for native Claude Desktop, Claude Duet (Aibo), and Claude Code CLI using Clash Party (dedicated port 17896 listener + REJECT fallback + fail-closed local PAC on 127.0.0.1:10000), ~/.claude/settings.json proxy pinning, and LuLu v4.6+ passive firewall rules. Includes an experimental FlClash route with a menu bar selector, separate browser and pf firewall. Use when setting up, verifying, troubleshooting, or rolling back macOS Claude IP isolation.
---

# Claude-Gargantua (macOS Only · No-VM)

**macOS Only · No-VM.** Configure and audit four-layer fail-closed IP leak isolation for native **Claude Desktop**, **Claude Duet (`Aibo`)**, and **Claude Code CLI** on macOS using **Clash Party** and **LuLu Firewall (v4.6.0+ passive mode)** directly on the host without a VM. This skill keeps Claude traffic pinned to a dedicated localhost listener (`127.0.0.1:17896`) backed by a `REJECT`-terminated proxy group and a fail-closed local PAC (`http://127.0.0.1:10000/pac`), preventing direct leaks even if Clash Party switches to Global/Direct mode or if all configured nodes go offline. (Directory path `skills/claude-ip-shield/` is preserved for backward compatibility.)

## Mandatory Safety Guardrails

Follow these rules before executing any command or editing any file:

1. **Always audit first**: run the bundled read-only script `scripts/audit_claude_ip.sh` before proposing any change. Note that exit `3` (`unverified`) means no failures were found but root-owned LuLu files could not be read without elevated privileges.
2. **Backup, diff, and confirm before any write**: before installing casks, editing Clash Party overrides, modifying `~/.claude/settings.json`, changing LuLu preferences/rules (including disabling `allowLocalHost`), or restarting Clash Party or Claude, back up every target file, display the exact diff or command, and obtain explicit user approval.
3. **Never bypass macOS security controls**: never disable SIP, code signing, or TCC. LuLu's macOS System/Network Extension approval must be clicked by the human user in **System Settings → General → Login Items & Extensions**.
4. **Never expose secrets or private data**: never read, print, log, or commit API keys, auth tokens, proxy credentials, cookies, or subscription URLs.

## Official Software Downloads & Homebrew Commands

Check whether each tool is already installed locally before suggesting installation. Install missing tools only after explicit user confirmation.

| Software | Homebrew Cask | Official Download / Release Page |
|---|---|---|
| **Clash Party** (formerly Mihomo Party) | `brew install --cask clash-party` | [mihomo-party-org/clash-party releases](https://github.com/mihomo-party-org/clash-party/releases) |
| **LuLu Firewall** (Objective-See, v4.6.0+) | `brew install --cask lulu` | [objective-see.org/products/lulu.html](https://objective-see.org/products/lulu.html) · [GitHub Releases](https://github.com/objective-see/LuLu/releases) |
| **Claude Desktop** | `brew install --cask claude` | [claude.com/download](https://claude.com/download) |
| **Claude Code CLI** | `brew install --cask claude-code` | [claude.com/product/claude-code](https://claude.com/product/claude-code) |

Verification tools:

- Real browser egress check: open `https://ip.net.coffee/claude/` in a real browser to inspect egress IP, Trust Score, DNS resolution, WebRTC UDP, and IPv6 posture.
- Optional third-party CLI diagnostic: `npx claude-leak-check` ([Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)); review the versioned false-positive notes in [references/verification-and-false-positives.md](references/verification-and-false-positives.md) before acting on its warnings.

> **Why not Proxifier?** Proxifier conflicts with Clash Party TUN mode, introduces redundant packet interception, and requires a paid license. LuLu v4.6.0+ passive mode is free, open-source, and enforces per-process fail-closed socket rules cleanly alongside Clash Party TUN mode.

## Choose the Route

If the user runs **FlClash** or asks for it, follow [references/flclash.md](references/flclash.md) instead of the Clash Party stages below. `flclash/setup.sh` sets up the dedicated core, menu bar selector, separate browser and CLI pinning; the FlClash override script and the pf firewall are guided steps. The guardrails above still apply. Do not install both routes: they use the same port.

## Workflow Overview

Execute these five stages in order:

1. Read-Only Audit: run `./scripts/audit_claude_ip.sh` (add `--offline` if no network access, `--pac-file <path>` to audit a local PAC offline, or `--json` for structured output) to capture the baseline across installed apps (including optional `Claude Duet.app`), port `17896` (with loopback TCP fallback if macOS `netstat` returns empty output under Homebrew `python3`), local PAC (`http://127.0.0.1:10000/pac`), `~/.claude/settings.json`, optional privacy flags (`telemetry_env`), stale unlinked CLI binaries (`stale_versions`), LuLu active preferences/rules, Claude Desktop `main.log` (`[bootPreconnect]` / `ERR_INVALID_HANDLE`), and isolated live proxy probes (`curl -q --noproxy '' --proxy http://127.0.0.1:17896`).
2. Software Check & Guided Install: identify missing apps from the table above, confirm with the user, and install via Homebrew Cask or official releases. If LuLu is newly installed, pause for the user to approve its Network Extension in System Settings.
3. Four-Layer Fail-Closed Hardening: apply the templates in `templates/` with explicit user confirmation per layer:
   - Layer 1 (Clash Party dedicated listener + `REJECT` fallback + fail-closed PAC): prefer `templates/clash-party-override.js` (primary JS Override with idempotent deduplication and placeholder/node validation) or `templates/clash-party-override.yaml` (`+listeners`/`+proxy-groups`/`+rules` prepend syntax) to bind `127.0.0.1:17896` (`udp: false`) to a `fallback` group ending in `REJECT`, block Claude/Aibo UDP/443 (QUIC), and route Anthropic domains, verification/telemetry domains, Claude processes, and WebRTC STUN ports (`3478`, `19302`) through that group while keeping non-Claude P2P STUN and other AI tools off the dedicated residential group. Pair with `templates/clash-party.pac` served on `http://127.0.0.1:10000/pac` so all 26 Anthropic, OAuth, verification, telemetry, compliance, and FCM endpoints return `PROXY 127.0.0.1:17896` with zero `DIRECT` fallback.
   - Layer 2 (`~/.claude/settings.json` proxy pinning): merge the 6 proxy keys from `templates/claude-settings.env.json` (`HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy`, `NO_PROXY`, `no_proxy` with IPv4/IPv6 loopback `localhost,127.0.0.1,::1` and no `*` or Anthropic domain bypasses). Note that higher-precedence managed/project/local settings or shell exports can override `~/.claude/settings.json`, and `claude remote-control` requires telemetry enabled (unset `DISABLE_TELEMETRY`, `DO_NOT_TRACK`, and `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` when using it).
   - Layer 3 (LuLu v4.6.0+ passive mode): disable `allowLocalHost` (`allowLocalHost=false`), review global allowlists, set `passiveMode=true`, `passiveModeAction=0` (allow unmatched non-Claude apps without pop-up fatigue while explicit `*:* -> Block` rules lock down Claude), `passiveModeRules=0`, and configure `templates/lulu-rules.template.json` in the LuLu UI. Allow `127.0.0.1:17896` **and** `127.0.0.1:10000` (local PAC port; omitting `10000` under `allowLocalHost=false` causes Claude Desktop to fall back to `(direct)` and fail with `net::ERR_INVALID_HANDLE` / `-5`) ONLY for `com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, and (when installed) `com.anthropic.aibo.macOS`; allow ONLY `127.0.0.1:17896` for `com.anthropic.claude-code`; block `ShipIt`, `chrome_crashpad_handler`, and 2 directory fallbacks `*:*`.
   - Layer 4 (fail-closed verification): confirm that when all configured Claude proxy nodes are unavailable, requests fail with no direct leak.
4. Live Verification: re-run `./scripts/audit_claude_ip.sh`, open `https://ip.net.coffee/claude/` in a real browser, and cross-check any optional `npx claude-leak-check` output against versioned false-positive notes.
5. Rollback: if any layer breaks connectivity or needs removal, restore from timestamped backups using the exact per-layer rollback steps.

## Bundled References & Templates

- Four-layer setup, `codesign` verification, LuLu precedence, and FAQ: [references/architecture-and-layers.md](references/architecture-and-layers.md)
- FlClash route (experimental): [references/flclash.md](references/flclash.md) and `flclash/`
- iPhone Shadowrocket companion guide (Claude iOS & Claude Duet iOS, rule-level fail-closed boundary): [references/iphone-shadowrocket.md](references/iphone-shadowrocket.md)
- Live verification checklist, exit codes, and `claude-leak-check` false positives: [references/verification-and-false-positives.md](references/verification-and-false-positives.md)
- Backup, rollback, and troubleshooting: [references/rollback-and-troubleshooting.md](references/rollback-and-troubleshooting.md)
- Read-only audit script: `scripts/audit_claude_ip.sh` (run `--help` for flags, exit codes `0`/`1`/`2`/`3`, and sanitized JSON schema)
- Generic templates: `templates/clash-party-override.js` (primary), `templates/clash-party-override.yaml` (`+key` prepend), `templates/clash-party.pac` (fail-closed local PAC on `127.0.0.1:10000`), `templates/claude-settings.env.json`, `templates/lulu-rules.template.json` (reference rule spec & audit baseline), `templates/shadowrocket-iphone.conf` (sanitized iPhone Shadowrocket companion config)
