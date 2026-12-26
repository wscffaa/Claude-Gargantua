# FlClash route (macOS, experimental)

Use this route when the Mac runs FlClash instead of Clash Party. It keeps the same contract: Claude goes through `127.0.0.1:17896` or fails.

```text
Claude Code, Claude Browser ► 127.0.0.1:17896 ► dedicated core ► selected node or REJECT
Other apps ► FlClash TUN ─┬─ Claude rules ► 127.0.0.1:17896
                          └─ everything else ► current subscription
Direct connections to Anthropic's published ranges ► blocked by pf
```

A second mihomo core owns the port, so switching the subscription, node or mode in FlClash does not change it.

| File in `flclash/` | Purpose |
|---|---|
| `setup.sh` | `check` (read-only), `install`, `uninstall`. Runs without sudo |
| `egress.example.yaml` | Dedicated core: manual selection, `REJECT` first, no automatic failover, no `DIRECT` |
| `ClaudeRoute.swift` | Menu bar selector: switch, block, measure and test routes |
| `claude_browser.py` | Separate Chrome profile fixed to port 17896, with QUIC off and WebRTC UDP limited to the proxy |
| `flclash-relay.js` | FlClash override that relays Claude traffic caught by TUN and rejects its UDP |
| `killswitch.sh` | pf firewall: `install`, `status`, `remove`. Needs sudo |

## Agent procedure

Run the commands from the Skill directory.

1. Run `bash flclash/setup.sh check`. It writes nothing. Offer to install missing tools (`brew install mihomo`, `xcode-select --install`). On a `conflict`, find out what owns port 17896 and let the user decide. Do not stop it yourself.
2. Tell the user what `install` changes, and ask once for approval:
   - `~/.config/claude-egress/` (private node file)
   - two LaunchAgents named `local.claude-egress.*`
   - `Claude Route.app` and `Claude Browser.app` in `~/Applications`
   - the six proxy keys in `~/.claude/settings.json`, after a timestamped backup
3. Run `bash flclash/setup.sh install`. Exit code 4 means it only created the node file. Ask the user to fill in nodes they are authorized to use, in their own editor. Do not ask for credentials in chat, and do not print the file. Then run `install` again.
4. Guide the user through the parts only they can do:
   - Pick a route from the shield in the menu bar. A new install starts blocked.
   - Add `flclash/flclash-relay.js` as an override script in FlClash, attach it to **every** profile, and use rule mode with TUN on. Do not edit FlClash's database.
   - Run `sudo sh flclash/killswitch.sh install` in their terminal.
5. Verify, then restart Claude Code.

## Verify

```sh
sudo sh flclash/killswitch.sh status
curl -q -sS --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 -o /dev/null -w '%{http_code}\n' https://api.anthropic.com/v1/models
```

An unauthenticated request through a healthy node normally returns 401. Click **Block** in the menu and repeat. The request must now fail. Never test by sending a direct request to Claude.

`audit_claude_ip.sh` checks the Clash Party layout. Its listener and settings checks apply here. PAC and LuLu findings are expected if you do not use those layers.

## Limits

- The relay needs FlClash rule mode. Global and direct modes skip it. Claude Code and Claude Browser are pinned to the port and unaffected.
- Without the script attached, a profile sends Claude Desktop through its own nodes.
- The firewall covers `160.79.104.0/23` and `2607:6bc0::/48`. It does not cover shared CDN or third-party addresses, and it allows every `utun` interface, including other VPNs.
- The relay covers Claude's own domains. Shared verification and telemetry domains stay on the everyday route for unpinned apps.
- LuLu and the PAC from the Skill remain optional extra layers for Claude Desktop.
- The core is bound to the interface that was active at install time. After moving between Wi-Fi and Ethernet, change `interface-name` and the `#en0` suffixes in the node file, then run `install` again.
- Claude Browser does not change its time zone or language. It prevents accidental direct connections and does not affect account or regional eligibility.

## Roll back

```sh
bash flclash/setup.sh uninstall
sudo sh flclash/killswitch.sh remove
```

Then detach the FlClash script and restore `~/.claude/settings.json` from its `.bak` copy. The node file and browser profile are kept.
