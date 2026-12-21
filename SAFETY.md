# Operational Safety & Boundaries

English | [中文](SAFETY.zh.md)

This document defines the operational safety boundaries, host-modification guarantees, and rollback contracts of `claude-ip-shield`. For private vulnerability reporting, see [SECURITY.md](SECURITY.md). For community behavior guidelines, see [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## What `claude-ip-shield` Touches (Only After Confirmation)

Every workflow starts with the strictly read-only script `skills/claude-ip-shield/scripts/audit_claude_ip.sh`. No file, proxy rule, or firewall setting is written until the operator reviews a timestamped backup plan, inspects the exact diff or command, and grants explicit confirmation:

| Target | Exact Scope Modified | Backup & Guardrail |
|---|---|---|
| Clash Party Override (`clash-party-override.js` / `.yaml`) | Adds dedicated loopback listener `127.0.0.1:17896`, `REJECT`-terminated fallback group, and top Claude/Aibo routing rules | Saved as a separate local override; existing subscription profiles remain untouched |
| Clash Party System PAC (`clash-party.pac`) | Serves `http://127.0.0.1:10000/pac` routing 18 Anthropic/OAuth/FCM/compliance endpoints strictly to `PROXY 127.0.0.1:17896` | Standalone PAC template; reversible in one click in Clash Party System Proxy settings |
| `~/.claude/settings.json` | Merges only the 6 allowlisted `env` keys (`HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy`, `NO_PROXY`, `no_proxy`) | Timestamped copy (`~/.claude/settings.json.bak.<TIMESTAMP>`) created before any edit; all other keys preserved |
| LuLu v4.6.0+ Preferences & Rules | Sets `passiveMode=true`, `passiveModeAction=0`, `passiveModeRules=0`, `allowLocalHost=false`, `useAllowList=false`, and per-signature rules for Anthropic `Q6L2SF6YDW` binaries | Configured directly via the LuLu UI and backed up via LuLu's native Export Rules action |

## What Is Never Read, Printed, Logged, or Touched

- **Zero credential or secret access**: `audit_claude_ip.sh` and the skill never read, print, log, or transmit API keys (`ANTHROPIC_API_KEY`), auth tokens, proxy usernames/passwords, browser cookies, subscription URLs, or node names.
- **Zero raw diagnostic leaks**: `--json` and text reports emit only sanitized booleans, counts, and enums (`schemaVersion: 1`) — never raw proxy URLs, `NO_PROXY` hostnames, active LuLu profile names, raw `curl` stderr, raw `main.log` lines, or user IPs.
- **Zero privilege escalation**: `audit_claude_ip.sh` never invokes `sudo` and never writes to disk; when root-owned LuLu files cannot be read, it exits `3` (`unverified`) rather than escalating privileges or faking a pass.
- **Zero unrelated host changes & zero telemetry**: unrelated macOS apps, system files, SSH keys, and shell profiles are never modified, and the tool makes zero analytics or phone-home requests.

## Human-Only OS Approval Gates

- **macOS Network Extension approval**: enabling LuLu's System/Network Extension in **System Settings → General → Login Items & Extensions** must always be clicked by the human user.
- **No security bypasses**: `claude-ip-shield` never disables macOS System Integrity Protection (SIP), Gatekeeper, code signing, or TCC permissions.

## Independent Per-Layer Rollback

Every layer reverts independently without affecting the rest of macOS networking:

1. **Layer 1 (Clash Party)**: detach the local Override and switch System Proxy PAC off in Clash Party, then reload.
2. **Layer 2 (`~/.claude/settings.json`)**: restore `~/.claude/settings.json.bak.<TIMESTAMP>` or remove only the 6 `env` proxy keys.
3. **Layer 3 (LuLu)**: delete the Anthropic `Q6L2SF6YDW` rules and 2 directory fallbacks in LuLu → **Rules**, and restore `allowLocalHost` if desired.

Full step-by-step rollback and troubleshooting commands live in [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md).
