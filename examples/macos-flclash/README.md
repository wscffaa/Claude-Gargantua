# macOS FlClash example (experimental)

This standalone example applies the [four-layer egress policy](../../skills/claude-ip-shield/references/architecture-and-layers.md) to a Mac that uses FlClash instead of Clash Party. The supported Skill stays on Clash Party. Nothing in the plugin installs or runs these files.

The main difference from the Skill is a second, dedicated mihomo core that owns `127.0.0.1:17896`. Switching the everyday subscription, node or mode in FlClash does not change or restart it.

```text
Claude Code ──────────────► 127.0.0.1:17896 ► dedicated core (en0) ► selected node or REJECT
Browsers and other apps ──► FlClash TUN ─┬─ Claude rules ► 127.0.0.1:17896
                                         └─ everything else ► current subscription
```

| File | Purpose |
|---|---|
| `egress.example.yaml` | Dedicated core. Manual selection, `REJECT` by default, no automatic failover and no `DIRECT` |
| `flclash-relay.js` | FlClash override script that relays Claude traffic caught by TUN and rejects its UDP |
| `test_example.py` | Offline tests with synthetic nodes on loopback |

## Scope and limits

- The relay only works in FlClash **rule mode** with TUN on. Global and direct modes skip rules. Clients pinned to port 17896 are unaffected by the mode.
- Attach the script to **every** profile. A profile without it sends Claude traffic from unpinned apps to its own nodes.
- Layers 2 and 3 are unchanged: use the [settings template](../../skills/claude-ip-shield/templates/claude-settings.env.json) and the LuLu rules from the Skill. Without LuLu, an app that ignores proxies can still connect directly while FlClash is closed.
- Claude Desktop needs a system PAC as described in the Skill. This example does not serve one.
- The relay covers Claude's own domains. Shared third-party verification and telemetry domains are left on the everyday route, because relaying them would also affect unrelated sites. Pinned clients send all of their traffic through 17896 regardless.
- `audit_claude_ip.sh` expects the Clash Party PAC port 10000, so PAC and LuLu checks can report a mismatch in other setups.
- `en0` is assumed to be the active interface. Adjust every occurrence for a wired connection.

## Set up

Requires FlClash, `mihomo` (`brew install mihomo`) and nodes you are authorized to use. Back up your configuration first. If an existing override listens on 17896, remove that listener before starting the core.

```sh
dir="$HOME/.config/claude-egress"
(umask 077 && mkdir -p "$dir" && cp egress.example.yaml "$dir/egress.yaml")
```

Edit the copy, replace both placeholder nodes and keep it private. Validate it and run it in the foreground:

```sh
mihomo -t -d "$dir" -f "$dir/egress.yaml"
mihomo -d "$dir" -f "$dir/egress.yaml"
```

The core starts closed. Select a node explicitly. The choice is remembered across restarts:

```sh
curl -q -sS --noproxy '*' --unix-socket "$dir/control.sock" -X PUT \
  -H 'Content-Type: application/json' -d '{"name":"residential-a"}' \
  http://localhost/proxies/claude-egress
```

Send `{"name":"REJECT"}` to block Claude again. Existing connections keep their old route until closed, so drop them after a change:

```sh
curl -q -sS --noproxy '*' --unix-socket "$dir/control.sock" -X DELETE http://localhost/connections
```

Then add `flclash-relay.js` as an override script in FlClash, attach it to each profile and reload the active one.

## Verify and roll back

```sh
python3 test_example.py -v
curl -q -sS --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 -o /dev/null -w '%{http_code}\n' https://api.anthropic.com/v1/models
```

An unauthenticated request through a healthy node normally returns 401. Select `REJECT` and repeat. The request must fail instead of using another route.

To undo the changes, detach the script from every profile, stop the core and delete its private directory. Restore the previous Claude settings and LuLu rules if you changed them.
