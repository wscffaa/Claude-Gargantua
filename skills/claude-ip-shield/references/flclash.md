# FlClash Guide

> Contributed by [@lucasmen9527](https://github.com/lucasmen9527). The FlClash part has not been tested on real hardware by the maintainer. Public CI runs its tests with pinned `mihomo` `v1.19.34`, simulated nodes, and a stand-in for `launchctl`.

Use this guide when FlClash is your proxy client. The design is the same as with Clash Party: Claude leaves only through `127.0.0.1:17896`, or not at all. FlClash changes how traffic reaches that port (layer 1) and which firewall blocks the rest (layer 3).

Claude Code and Claude Browser always use the port directly. For Claude Desktop, choose one path:

| | TUN | PAC and LuLu |
|---|---|---|
| How Desktop reaches the port | FlClash TUN and `flclash-relay.js` | The macOS automatic proxy setting and a local PAC file |
| Depends on FlClash's mode, TUN, and profile | Yes | No |
| Firewall | `pf`, for Anthropic's published address ranges | LuLu, for everything the Claude apps send. `pf` is optional |
| Set up with | Steps 1 to 7 below | Steps 1 to 5 below, a route from the menu, then [PAC and LuLu](#pac-and-lulu) |

```text
Claude Code, Claude Browser ──────────────────────► 127.0.0.1:17896 ► dedicated core ► dedicated fallback or REJECT
Claude Desktop ► FlClash TUN ─┬─ Claude rules ────► 127.0.0.1:17896
                              └─ everything else ─► your current subscription
```

The port belongs to a second `mihomo` core that runs beside FlClash. Changing the subscription, node, or mode in FlClash does not affect it.

> **With TUN, Claude Desktop is protected only while FlClash is in rule mode, TUN is on, and `flclash-relay.js` is attached to the active profile.** Direct mode sends Desktop straight out, and `pf` then stops only Anthropic's published address ranges. Global mode, or a profile without the script, sends Desktop through your everyday nodes. Claude Code and Claude Browser use the port directly and are not affected.

> **With TUN, do not use the strict LuLu rules for Claude Desktop.** They allow only ports `17896` and `10000` on `127.0.0.1`, so they would block Desktop traffic that goes through TUN. The audit fails if it finds them. With PAC, the same rules are required.

## Files

| File in `flclash/` | Purpose |
|---|---|
| `setup.sh` | `check` changes nothing. `install` and `uninstall` manage the core, both apps, and the CLI settings. `pac-install` and `pac-remove` manage the PAC service. Never needs `sudo` |
| `pac_server.py` | Serves the PAC file on `127.0.0.1:10000`. FlClash has no PAC server |
| `egress.example.yaml` | Template for the core's node file |
| `flclash-relay.js` | FlClash override script that sends Claude traffic to the port and rejects its UDP |
| `killswitch.sh` | The `pf` firewall: `install`, `status`, `remove`. Needs `sudo` |
| `ClaudeRoute.swift` | Menu bar app for choosing, testing, and blocking routes |
| `claude_browser.py` | Separate Chrome profile fixed to the port, with QUIC off and WebRTC UDP limited to the proxy |

## Install

Run the commands from the Skill directory (`skills/claude-ip-shield/`). If Clash Party is installed, follow [Switch clients](#switch-clients) first.

1. **Check.** Run `bash flclash/setup.sh check`.
   - `missing`: offer to install the tool, with `brew install mihomo` or `xcode-select --install`.
   - `conflict`: another program uses port `17896`. Find out which one and let the user decide. Do not stop it yourself.
   - `stopped`: the core from an earlier install is not listening. `install` restarts it.
2. **Ask once for approval.** `install` writes:
   - `~/.config/claude-egress/`, which holds the private node file, the last selected route, and the core's log
   - two LaunchAgents named `local.claude-egress.*`
   - `Claude Route.app` in `~/Applications`, and `Claude Browser.app` if Chrome is installed
   - the 6 proxy keys in `~/.claude/settings.json`, after backing up an existing file
3. **Create the node file.** Run `bash flclash/setup.sh install`. The first run creates `~/.config/claude-egress/egress.yaml`, changes nothing else, and exits with code 4.
4. **Fill in the nodes.** The user replaces the placeholders in their own editor, with nodes they are authorized to use. Do not ask for credentials in chat, and do not print the file. Keep `REJECT` first in the `claude-egress` switch. Keep the two exclusive static nodes in primary and backup order, followed by `REJECT`, in `🔒 Anthropic`. Leave the listener, `external-controller-unix`, and `tun` as they are.
5. **Install.** Run `bash flclash/setup.sh install` again. If it rejects the node file, it names the setting to fix. A new install starts on `REJECT`, so Claude is blocked until a route is chosen. A reinstall keeps the last selected route and prints it.
6. **Finish by hand.** Only the user can do these steps:
   - Pick a route from the shield in the menu bar.
   - In FlClash, add `flclash/flclash-relay.js` as an override script, attach it to **every** profile, and use rule mode with TUN on. Do not edit FlClash's database.
   - Run `sudo sh flclash/killswitch.sh install` in a terminal.
7. **Verify** as described below, then restart Claude Code.

### PAC and LuLu

Do this after step 5, once you have picked a route. The installer uses the [Clash Party template](../templates/clash-party.pac) and the same LuLu rules. Loopback and private addresses use DIRECT. Protected hosts use the dedicated core. Other public hosts use the FlClash mixed port with a DIRECT fallback.

1. Run `bash flclash/setup.sh pac-install`. Add FlClash's mixed port if it differs from `7890`, for example `pac-install 7893`. This installs the LaunchAgent `local.claude-egress.pac` and changes no proxy setting.
2. Quit Claude Desktop. Configure LuLu from [lulu-rules.template.json](../templates/lulu-rules.template.json), as in the [LuLu guide](architecture-and-layers.md). **Do not skip this.** If the PAC file cannot be loaded, macOS connects directly, and only LuLu then stops the Claude apps.
3. Turn off **System Proxy** in FlClash. It would replace the PAC setting. TUN can stay on.
4. Point each network service you use at the PAC file, after noting the current value:
   ```sh
   networksetup -getautoproxyurl Wi-Fi
   networksetup -setautoproxyurl Wi-Fi http://127.0.0.1:10000/pac
   ```
5. Run `./scripts/audit_claude_ip.sh --client flclash --desktop-path pac`. It checks the system PAC, the PAC service, the LuLu rules, and the Claude Desktop log. Install Node.js to verify the PAC's routing decisions. If you serve the PAC file yourself, also pass its URL with `--pac-url` and specify `--pac-port` when it differs from `10000`.

LuLu covers only the Claude apps. Another program, such as your everyday browser or a script, can still connect directly when FlClash is off. Add `pf` if that matters to you.

### Choose routes by hand

The example node file has one primary and one backup behind `🔒 Anthropic`, and mihomo switches between them. To decide every switch yourself, remove that group and list the nodes in the outer selector. `Claude Route.app` then shows each node:

```yaml
proxy-groups:
  - name: claude-egress
    type: select
    empty-fallback: REJECT
    proxies: [REJECT, residential-a, residential-b]
```

In this form a node may also set `dialer-proxy` to go through a relay node. If the selected node fails, Claude stays offline until you pick another one.

### If an install fails

`install` changes the Claude Code settings last, and only after the core owns the port and answers on it. If a step before that fails or is interrupted, it stops the new services and puts the previous apps and services back. If something cannot be put back, it keeps the snapshots and prints where they are. Fix the reported problem and run `install` again.

If it stops because a service is loaded but its plist is missing, run `bash flclash/setup.sh uninstall` first.

## Verify

```sh
./scripts/audit_claude_ip.sh --client flclash
sudo sh flclash/killswitch.sh status
curl -q -sS --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 -o /dev/null -w '%{http_code}\n' https://api.anthropic.com/v1/models
```

1. **Audit.** Exit code `3` is the best possible result here. The audit never uses `sudo` and cannot see `pf` or FlClash's mode, TUN, and scripts, so it always reports `flclash_runtime` as `unverified`. It must report no failures.
2. **Firewall.** Skip this if you use PAC and LuLu without `pf`. `status` exits `0` only if `pf` is enabled, outbound traffic reaches this script's rules, and those rules are unchanged. If your own `pf` rules make that unclear, it reports that it could not verify the firewall.
3. **Route.** The `curl` request normally returns `401` through a working node. Click **Block** in the menu and repeat it: it must now fail. Then pick your route again. Never test by sending Claude a direct request.
4. **Browser.** Open `https://ip.net.coffee/claude/` in `Claude Browser.app`. Your everyday browser takes a different exit, so its result says nothing about Claude's.
5. **Claude Desktop.** With PAC, the audit covers this. With TUN, open Desktop and confirm in FlClash's connection list that its traffic goes to `claude-relay`.

## Limits

- **All probes fail.** On mihomo v1.19.34, the enabled fallback group tries its dedicated primary when no candidate passes the probe. A working primary still carries requests. A down primary fails the dial. **Block** selects `REJECT` on the outer switch and rejects requests regardless of probe results. See [dedicated route admission](local-privacy.md#dedicated-route-admission).

- **Firewall:** the `pf` rules cover Anthropic's published inbound ranges `160.79.104.0/23`, `153.61.224.0/22`, and `2607:6bc0::/48` (checked 2026-12-27). They do not cover CDN or third-party addresses, and they allow every `utun` interface from 0 to 31, including other VPNs.
- **Shared domains.** The relay uses the same 6 process and path rules and 26 Claude and related domain suffixes as Clash Party. Their UDP is rejected for every app, and TCP uses the dedicated route. An unrelated app contacting one of those shared services will also fail while the dedicated route is blocked.
- **STUN and local traffic.** Loopback and private CIDRs stay direct before ports `3478` and `19302` are rejected. Keep fake-IP ranges outside these CIDRs. Put explicit `x.ai`, `grok.com` and `githubcopilot.com` routes in the general profile before broad AI rulesets.
- **Existing installations.** The installer still accepts existing static manual selectors and leaves their node files intact. To adopt dedicated failover, quit all Claude clients, back up the private node file and start from the current [example](../flclash/egress.example.yaml). Replace the placeholders locally, reinstall, then choose `🔒 Anthropic` from the menu. Verify the route and Block before reopening Claude.

## Switch clients

Only one program can own the port, and the old protection must stay up until every Claude app is closed. If a step fails, keep the Claude apps closed or restore the old setup.

1. Quit Claude Desktop, Claude Duet (`Aibo`), and every Claude Code session.
2. Prepare the new client's configuration while the old setup keeps running.
3. Stop the old setup:
   - **Clash Party to FlClash:** turn off Clash Party's `17896` listener and PAC. If you will use TUN, disable the strict LuLu rules for Claude Desktop.
   - **FlClash to Clash Party:** follow [Roll back](#roll-back), but keep the 6 proxy keys, because Clash Party uses the same ones.
4. Run `bash flclash/setup.sh check` and confirm that it reports port `17896` as free.
5. Set up the new client and its firewall, then run `./scripts/audit_claude_ip.sh --client flclash` or `--client clash-party`. Name the client explicitly, because automatic detection can pick the wrong one while both apps are installed.
6. Reopen the Claude apps once the audit reports no failures and the manual checks pass.

## Roll back

With PAC, first quit the Claude apps and turn off Automatic Proxy Configuration on each configured macOS network service. Run `bash flclash/setup.sh pac-remove` and confirm exit `0` before continuing. Both `pac-remove` and `uninstall` refuse if the local PAC is in use or the proxy settings cannot be verified. Remove the LuLu rules last.

```sh
bash flclash/setup.sh uninstall
# Only if you installed the pf firewall (required with TUN, optional with PAC)
sudo sh flclash/killswitch.sh remove
```

Then detach `flclash-relay.js` in FlClash. `uninstall` removes the services and both apps. If it cannot confirm that a service has stopped, it exits with an error and keeps the files, so you can run it again. `remove` deletes the `pf` rules but leaves `pf` itself enabled.

Two things stay on purpose:

- `~/.config/claude-egress/` and the browser profile, so that a reinstall keeps your nodes and route.
- The 6 proxy keys in `~/.claude/settings.json`. Claude Code cannot connect until something serves the port again or you remove the keys.

To remove the keys, delete only `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy`, `NO_PROXY`, and `no_proxy` from `env`. If you had proxy settings before the install, copy their old values from `~/.claude/settings.json.claude-egress-*.bak`. Do not restore the whole backup, because that would undo later edits. There is no backup if the settings file did not exist or already had these 6 keys.
