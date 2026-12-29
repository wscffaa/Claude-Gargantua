# Operational Safety & Boundaries

English | [中文](SAFETY.zh.md)

Use this project only on systems and networks you are authorized to manage. Respect service terms and access restrictions. For suspected vulnerabilities, follow [Security](SECURITY.md). For abuse, see the [Code of Conduct](CODE_OF_CONDUCT.md).

## Before changing anything

Start with the read-only `skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline` if you have permission to inspect local state. Review the exact command or diff, make a dated backup, and get approval before each change. Setup and removal commands can modify the host as soon as you run them.

| Target | Exact Scope Modified | Backup & Guardrail |
|---|---|---|
| Clash Party Override (`clash-party-override.js` / `.yaml`) | Adds dedicated loopback listener `127.0.0.1:17896`, `REJECT`-terminated fallback group, and top Claude/Aibo routing rules | Saved as a separate local override; existing subscription profiles remain untouched |
| Clash Party System PAC (`clash-party.pac`) | Serves `http://127.0.0.1:10000/pac` routing 26 Anthropic/OAuth/FCM/compliance endpoints strictly to `PROXY 127.0.0.1:17896` | Standalone PAC template; reversible in one click in Clash Party System Proxy settings |
| `~/.claude/settings.json` | Merges only the 6 allowlisted `env` keys (`HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy`, `NO_PROXY`, `no_proxy`) | Clash Party: manual backup before editing. FlClash `setup.sh`: backs up an existing file to `~/.claude/settings.json.claude-egress-*.bak`, replaces it in one atomic step, and stops without writing if the file changed during the install |
| LuLu v4.6.0+ Preferences & Rules (Clash Party, or FlClash with PAC) | Sets `passiveMode=true`, `passiveModeAction=0`, `passiveModeRules=0`, `allowLocalHost=false`, `useAllowList=false`, and per-signature rules for Anthropic `Q6L2SF6YDW` binaries | Configured directly via the LuLu UI and backed up via LuLu's native Export Rules action |
| FlClash user-space files (`flclash/setup.sh`) | Writes `~/.config/claude-egress/`, `~/Library/LaunchAgents/local.claude-egress.core.plist`, `~/Library/LaunchAgents/local.claude-egress.menu.plist`, `~/Applications/Claude Route.app`, and `~/Applications/Claude Browser.app` | Refuses symlink/hardlink/foreign-owned plists and non-socket `control.sock`; validates single-listener `REJECT`-first config; snapshots replaced apps/plists and preserves snapshots if restore fails. Runs without `sudo` |
| FlClash PAC service (`flclash/setup.sh pac-install`, optional) | Writes `~/Library/LaunchAgents/local.claude-egress.pac.plist` and `claude.pac`, `pac_server.py`, `pac.log` in `~/.config/claude-egress/` | Serves `http://127.0.0.1:10000/pac` on loopback. The user configures macOS Automatic Proxy Configuration. `pac-remove` refuses if the PAC is in use or the setting cannot be verified |
| FlClash `pf` firewall (`flclash/killswitch.sh`) | Installs `/Library/LaunchDaemons/local.claude-egress.killswitch.plist` and `/Library/Application Support/claude-egress/pf.rules`, and may enable `pf` | Requires `sudo` run directly by the user; `status` succeeds only if these rules are active and unchanged. `remove` deletes the daemon and rule file but may leave `pf` enabled |

## What an audit can tell you

The audit reads local state, including settings, hosts entries, application files, logs and relevant firewall preferences. Files may contain sensitive values even when the report omits them. Keep both text and JSON output private. Share only check names and statuses from synthetic examples.

`--offline` skips live PAC retrieval and external probes. Local checks can still inspect listeners or try a loopback connection. Without `--offline`, the audit can fetch the configured PAC and contact Claude, Anthropic and Sift endpoints. Review destinations and get permission before any live check.

| Exit | What to do |
|---|---|
| `0` | Review `warn` and `skip` entries even when the overall result is `pass`. |
| `1` | Stop and investigate the failed checks. A failure takes precedence over `unverified`. |
| `2` | Correct the arguments before relying on any output. |
| `3` | Verify missing evidence manually. Examples include unreadable LuLu rules and FlClash runtime state. |

The audit runs without `sudo` and reports a snapshot. It does not continuously enforce rules. Recheck after a client update, configuration edit or network change. Keep affected apps closed while required checks are unresolved.

## Network-Layer Protection Boundary

The proxy, PAC/relay rules, LuLu, and `pf` control where Claude connects and block direct fallbacks, but they cannot inspect or stop data sent inside allowed requests such as prompts, files, account identifiers, working directory, git context, or login email. Telemetry flags and a custom `ANTHROPIC_BASE_URL` do not remove model-request data or all background traffic; see [architecture-and-layers.md](skills/claude-ip-shield/references/architecture-and-layers.md#network-layer-boundary) for the full boundary and `includeGitInstructions` options.

If you use `claude remote-control`, variables that disable nonessential traffic or feature flags (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `CLAUDE_CODE_DISABLE_FEATURE_FLAGS`, `DISABLE_GROWTHBOOK`) and a non-Anthropic `ANTHROPIC_BASE_URL` make it unavailable; see the [remote-control trade-off](skills/claude-ip-shield/references/architecture-and-layers.md#claude-remote-control-trade-off) for `DISABLE_TELEMETRY`/`DO_NOT_TRACK` versions and Trusted Devices.

Preserve vendor signing and same-origin TLS. See [official app integrity](skills/claude-ip-shield/references/local-privacy.md#preserve-the-official-macos-app) and [input boundaries](skills/claude-ip-shield/references/local-privacy.md#before-you-press-send).

## Human-Only OS Approval Gates

- macOS Network Extension approval: enabling LuLu's System/Network Extension in **System Settings → General → Login Items & Extensions** must always be clicked by the human user.
- No security bypasses: `Claude-Gargantua` never disables macOS System Integrity Protection (SIP), Gatekeeper, code signing, or TCC permissions.

## Independent Per-Layer Rollback

Quit the affected apps first. Review each layer you changed. System proxy and firewall changes can affect other applications, so check shared settings before and after rollback.

1. Layer 1 (Clash Party): detach the local Override and switch System Proxy PAC off in Clash Party, then reload.
2. Layer 1 (FlClash). Quit the Claude apps. With PAC, turn off Automatic Proxy Configuration on each configured macOS network service, then run `bash skills/claude-ip-shield/flclash/setup.sh pac-remove`. Continue after it exits `0`. Run `bash skills/claude-ip-shield/flclash/setup.sh uninstall` and confirm exit `0` before removing the LuLu rules. This unloads the core, releases `127.0.0.1:17896`, and removes the core and menu LaunchAgents and both apps. It keeps `~/.config/claude-egress/` and the `settings.json` proxy keys. With TUN, detach `flclash/flclash-relay.js` in FlClash.
3. Layer 2 (`~/.claude/settings.json`): handle the three backup cases carefully — if a backup exists (for example FlClash `settings.json.claude-egress-*.bak` or your manual Clash Party backup), review any later edits and revert only the 6 `env` proxy keys; if no backup exists because `settings.json` was newly created, remove only those 6 keys (or delete the file only if nothing else was added); if no backup exists because the 6 keys were already pinned, edit those 6 keys manually or check an earlier backup of your own.
4. Layer 3 (LuLu): delete the Anthropic `Q6L2SF6YDW` rules and 2 directory fallbacks in LuLu → **Rules**, and restore `allowLocalHost` if desired.
5. Layer 3 (`pf`, FlClash): run `sudo sh skills/claude-ip-shield/flclash/killswitch.sh remove`. This removes `/Library/LaunchDaemons/local.claude-egress.killswitch.plist` and `/Library/Application Support/claude-egress/pf.rules`, and may leave `pf` enabled.

Full step-by-step rollback and troubleshooting commands live in [skills/claude-ip-shield/references/rollback-and-troubleshooting.md](skills/claude-ip-shield/references/rollback-and-troubleshooting.md) (Clash Party) and [skills/claude-ip-shield/references/flclash.md](skills/claude-ip-shield/references/flclash.md) (FlClash).
