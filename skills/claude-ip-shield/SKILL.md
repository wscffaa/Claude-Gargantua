---
name: claude-ip-shield
description: >-
  Configure and audit macOS fail-closed egress on 127.0.0.1:17896 for Claude Desktop, Claude Duet (Aibo), and Claude Code. Supports Clash Party with LuLu, and FlClash with pf or LuLu. Includes read-only privacy checks and an iPhone Shadowrocket template.
---

# Claude-Gargantua (macOS Primary · No-VM)

Set up and audit fail-closed IP protection for native **Claude Desktop**, **Claude Duet (`Aibo`)**, and **Claude Code CLI** on macOS, without a VM. Claude reaches the network only through `127.0.0.1:17896`. If the proxy fails, Claude is blocked and never connects directly.

Run the commands in this guide from the Skill directory (`skills/claude-ip-shield/` in the repository).

## One Design, Two Options

The user makes one choice, the proxy client, and it also decides the firewall. Everything else is shared.

| Layer | With Clash Party | With FlClash |
|---|---|---|
| 1. Proxy client on `127.0.0.1:17896` (`udp: false`, no `DIRECT`, UDP of matched Claude traffic rejected) | Override plus local PAC at `http://127.0.0.1:10000/pac`; `fallback` group ending in `REJECT` | Dedicated `mihomo` core starts blocked. Pick a route or enable dedicated failover from the menu. Desktop uses TUN (`flclash/flclash-relay.js` in rule mode) or a local PAC file (`bash flclash/setup.sh pac-install`) |
| 2. CLI settings | The 6 proxy keys from `templates/claude-settings.env.json` in `~/.claude/settings.json` | Same keys, written by `bash flclash/setup.sh install` |
| 3. Firewall | LuLu v4.6.0+ passive mode, per Claude app | `pf` rules from `flclash/killswitch.sh`, for Anthropic's published address ranges only. With PAC: the LuLu rules, and `pf` is optional |
| 4. Read-only audit | `./scripts/audit_claude_ip.sh --client clash-party` | `./scripts/audit_claude_ip.sh --client flclash` |
| Guide | [references/architecture-and-layers.md](references/architecture-and-layers.md) | [references/flclash.md](references/flclash.md) |

**With FlClash, match the LuLu rules to the Desktop path.** The strict Desktop rules allow only ports `17896` and `10000` on `127.0.0.1`. PAC needs them to stay fail-closed; with TUN they would block Desktop.

The FlClash part has not been tested on real hardware by the maintainer. Tell the user before they choose it.

## Mandatory Safety Guardrails

1. **Always audit first**: run `./scripts/audit_claude_ip.sh` (read-only, never uses `sudo`). Exit `3` (`unverified`) means no failures were found but privileged or manual checks remain (for example root-owned LuLu files, `pf` status, or FlClash TUN/relay state).
2. **Backup, diff, and confirm before any write**: before installing apps, editing overrides, modifying `~/.claude/settings.json`, changing LuLu rules, installing `pf`, or restarting services, back up every target, show the exact diff or command, and obtain explicit user approval.
3. **Never bypass macOS security controls**: never disable SIP, code signing, or TCC. LuLu's Network Extension approval in **System Settings → General → Login Items & Extensions** must be clicked by the human user.
4. **Never expose secrets or private data**: never read, print, log, or commit API keys, auth tokens, proxy credentials, cookies, or subscription URLs.

## Workflow

1. **Audit.** Run `./scripts/audit_claude_ip.sh --offline`. Omit `--offline` for live probes, and add `--json` for structured output.
2. **Choose the client.** Use the one the audit detects. Ask the user only if both apps are installed without `local.claude-egress.core.plist`, or if neither is installed. If the user has no preference, suggest Clash Party. If the audit reports `local.claude-egress.core.plist` without `FlClash.app`, resolve that first. From here on, pass `--client` explicitly.
3. **Set up layers 1 to 3** by following the guide for that client:
   - **Clash Party:** install missing tools after confirmation, apply `templates/clash-party-override.js` (or `.yaml`) and `templates/clash-party.pac`, merge the 6 proxy keys, then configure LuLu from `templates/lulu-rules.template.json`.
   - **FlClash:** run `bash flclash/setup.sh check`, then `install`. The first `install` creates the node file and exits with code 4. Run it again once the user has filled in the nodes, then guide them through picking a route and setting up one Desktop path.
     - **TUN:** attach the relay script to every profile, then run `sudo sh flclash/killswitch.sh install`.
     - **PAC:** run `bash flclash/setup.sh pac-install`, passing the FlClash mixed port if it differs from `7890`, and configure LuLu from `templates/lulu-rules.template.json`. Turn off **System Proxy** in FlClash. In macOS, set **Automatic Proxy Configuration** to `http://127.0.0.1:10000/pac` on each network service in use.
4. **Verify.** Run the audit without `--offline`, then open `https://ip.net.coffee/claude/` in a browser that uses `127.0.0.1:17896` (`Claude Browser.app` with FlClash). Make the nodes unavailable, or click **Block** with FlClash, and confirm that requests through the port fail. Never send a direct request to Claude.
   - **FlClash TUN:** use `--client flclash --desktop-path tun`. Confirm rule mode, TUN, the relay script on the active profile, and `sudo sh flclash/killswitch.sh status`.
   - **FlClash PAC:** use `--client flclash --desktop-path pac`. Verify macOS PAC, the LuLu rules, and the Claude Desktop log after a protected restart. Check `pf` status if the optional rules were installed.
5. **Roll back** when asked, one layer at a time: [references/rollback-and-troubleshooting.md](references/rollback-and-troubleshooting.md) for Clash Party, or [references/flclash.md](references/flclash.md#roll-back) for FlClash.

`claude remote-control` is unavailable when variables that disable nonessential traffic or feature flags (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `CLAUDE_CODE_DISABLE_FEATURE_FLAGS`, `DISABLE_GROWTHBOOK`) or a non-Anthropic `ANTHROPIC_BASE_URL` are set; see [references/architecture-and-layers.md](references/architecture-and-layers.md#claude-remote-control-trade-off) for `DISABLE_TELEMETRY`/`DO_NOT_TRACK` versions and Trusted Devices.

## Switching Between Clients

Only one program can own `127.0.0.1:17896`, and the old protection must stay up until every Claude app is closed. If a step fails, keep the Claude apps closed or restore the old setup.

1. Quit Claude Desktop, Claude Duet (`Aibo`), and every Claude Code session.
2. Prepare the new client's configuration while the old setup keeps running.
3. Stop the old setup, then run `bash flclash/setup.sh check` to confirm that port `17896` is free:
   - **Leaving Clash Party:** turn off its `17896` listener and PAC, and disable the strict LuLu Desktop rules.
   - **Leaving FlClash with PAC:** with the Claude apps closed, turn off **Automatic Proxy Configuration** on each configured macOS network service. Run `bash flclash/setup.sh pac-remove`, then `bash flclash/setup.sh uninstall`. Require exit `0` at each step before removing the Claude LuLu rules. Remove the optional `pf` rules if the user no longer wants them.
   - **Leaving FlClash with TUN:** run `bash flclash/setup.sh uninstall` (it must exit `0`), detach `flclash-relay.js`, and run `sudo sh flclash/killswitch.sh remove` if the user no longer wants the `pf` rules.
4. Set up the new client and its firewall, then verify as in step 4 of the workflow.
5. Reopen the Claude apps once the audit reports no failures and the manual checks pass.

## Bundled References & Templates

- Clash Party and LuLu setup, shared CLI settings, `codesign` checks, and FAQ: [references/architecture-and-layers.md](references/architecture-and-layers.md)
- FlClash and `pf` setup, menu bar app, separate browser, and rollback: [references/flclash.md](references/flclash.md) and `flclash/`
- iPhone Shadowrocket companion guide (rule-level fail-closed boundary): [references/iphone-shadowrocket.md](references/iphone-shadowrocket.md)
- Live verification checklist, exit codes, and `claude-leak-check` false positives: [references/verification-and-false-positives.md](references/verification-and-false-positives.md)
- Local port migration, vendor signing, and privacy controls: [references/local-privacy.md](references/local-privacy.md#dual-listener-migration) · [中文](references/local-privacy.zh.md#dual-listener-migration)
- Clash Party rollback and troubleshooting: [references/rollback-and-troubleshooting.md](references/rollback-and-troubleshooting.md)
- Read-only audit script: `scripts/audit_claude_ip.sh` (`--help` for flags including `--client auto|clash-party|flclash`, exit codes `0`/`1`/`2`/`3`, and `schemaVersion: 1` JSON schema)
- Desktop bundle audit: check extracted paths and the `Contents/Resources/app.asar` directory index for `umber-finch.bin` in place. An unverifiable index warns. The check requires no unpacking or app modifications.
- Templates: `templates/clash-party-override.js` / `.yaml`, `templates/clash-party.pac`, `templates/claude-settings.env.json`, `templates/lulu-rules.template.json`, `templates/shadowrocket-iphone.conf`
