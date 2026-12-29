# Verification Checklist & Known False Positives

Run verification after applying or modifying any layer, and periodically after Clash Party, LuLu, or Claude updates.

## 1. Bundled Read-Only Audit Script

Run the bundled script from the skill root:

```sh
./scripts/audit_claude_ip.sh
```

Useful flags:

- `--client auto|clash-party|flclash`: select the client profile explicitly (pass `--client` whenever both Clash Party and FlClash are installed or right after switching).
- `--desktop-path auto|tun|pac`: with FlClash, how Claude Desktop reaches the port. `auto` selects `pac` when it finds the managed PAC plist or macOS has an enabled PAC URL on the local PAC port. Use `--desktop-path pac` for an explicit PAC audit.
- `--json`: emit a compact, sanitized machine-readable JSON report (never echoes raw proxy URLs, credentials, `NO_PROXY` hostnames, raw `curl` stderr, raw log lines, or user IPs).
- `--offline`: skip live `curl` probes and live PAC fetch.
- `--port <port>`: audit a custom decimal dedicated proxy port (`1..65535`) instead of `17896`.
- `--pac-port <port>`: audit a custom decimal local PAC port (`1..65535`) instead of `10000`.
- `--pac-url <url>`: specify a self-managed PAC URL. Both clients default to `http://127.0.0.1:<pac-port>/pac`, with port `10000` for the managed service.
- `--pac-file <path>`: audit a local PAC file directly (works in `--offline` mode too).
- `--settings <path>`: inspect an alternate settings file.
- `--lulu-plist <path>` / `--lulu-rules <path>`: override default `/Library/Objective-See/LuLu/preferences.plist` and active-profile `rules.plist`.
- `--claude-log <path>`: override default `~/Library/Logs/Claude/main.log` for the optional `[bootPreconnect]` / `ERR_INVALID_HANDLE` check.
- `--claude-versions-dir <path>`: override default `~/.local/share/claude/versions` for the read-only `stale_versions` check.
- `--hosts-file <path>`: override default `/etc/hosts` for the read-only `hosts_file` check (also readable from `AUDIT_HOSTS_FILE`).
- Optional local inspection uses `AUDIT_APPS_DIR` (default `/Applications`) and `AUDIT_SENTRY_DIR` (default `~/Library/Application Support/Claude/sentry`). Isolated tests can also supply `AUDIT_NETSTAT_CMD`, `AUDIT_SCUTIL_CMD`, `AUDIT_PLUGINKIT_CMD` and `AUDIT_PS_CMD`.

### Exit codes

- `0`: all required checks verified and passed (warnings/skips allowed).
- `1`: one or more required checks failed.
- `2`: invalid CLI arguments.
- `3`: no failures detected, but one or more checks are `unverified` (for example, non-root execution cannot read `/Library/Objective-See/LuLu/rules.plist`; verify rules manually in the LuLu UI).

### Expected pass criteria

For FlClash with PAC, follow the [PAC and LuLu setup](flclash.md#pac-and-lulu) before running the audit. When removing it, follow the [PAC rollback order](flclash.md#roll-back) and confirm `pac-remove` succeeds before uninstalling the core.

| Check | Client | Expected Result |
|---|---|---|
| Installed apps | Both | Selected client (`Clash Party` or `FlClash`), Claude Desktop, and Claude Code CLI detected. LuLu is required with PAC. `Claude Duet.app` is optional. The audit warns on an orphaned `local.claude-egress.core.plist` |
| Dedicated listener | Both | `127.0.0.1:17896` in `LISTEN` state via `netstat -an -p tcp` (falls back to a read-only loopback TCP connect probe on `127.0.0.1:17896` only if `netstat` exits `0` with empty stdout, such as under Homebrew `python3` on macOS) |
| `~/.claude/settings.json` | Both | All 4 proxy keys equal `http://127.0.0.1:17896`; `NO_PROXY`/`no_proxy` cover unported `localhost`, `127.0.0.1`, `::1` with zero `*` or Anthropic domain bypasses |
| LuLu preferences | Clash Party and FlClash PAC | `disabled=false`, `passiveMode=true`, `passiveModeAction=0`, `passiveModeRules=0`, `allowLocalHost=false`, `useAllowList=false`. FlClash TUN skips the PAC-path preferences check |
| LuLu rules (`NSKeyedArchiver`) | Clash Party and FlClash PAC | The active plist must allow Claude Desktop, Helper and installed Duet only the exact loopback PAC and proxy endpoints. Claude Code gets the proxy endpoint only. The rules block other traffic, cover the two directory fallbacks, and have no conflicting external or global allow rules. Under FlClash TUN the audit instead checks for a conflicting Desktop full-traffic block |
| Fail-closed PAC (`pac`) | Clash Party and FlClash PAC | Verify the enabled macOS PAC, the 6 protected domains routed to `PROXY 127.0.0.1:17896` without a direct fallback, and the 20 recommended domains. FlClash PAC also checks the managed plist and loaded service and uses Node.js to verify routing. It expects `DIRECT` for loopback and accepts `DIRECT` or valid mixed-port routes for unrelated public hosts. Unknown system state, an uninspectable managed service, or missing Node.js yields `unverified` for FlClash PAC when no failure is found |
| FlClash runtime (`flclash_runtime`) | FlClash | The audit reports `unverified` pending manual checks. For TUN, confirm rule mode, enabled TUN, the relay on each profile, and `sudo sh flclash/killswitch.sh status`. For PAC, confirm FlClash System Proxy is off and check `pf` status if installed |
| Claude Desktop log (`claude_desktop_log`) | Both | With PAC, verify the latest `[bootPreconnect] proxy` line is `(proxied)` and check for recent `ERR_INVALID_HANDLE` errors in `~/Library/Logs/Claude/main.log`. A `(direct)` result fails. The audit skips an absent log and treats an available FlClash TUN log as observation only |
| Hosts file (`hosts_file`) | Both | Read-only scan of `/etc/hosts` (or `--hosts-file` / `AUDIT_HOSTS_FILE`): `fail` when `claude.ai`, `claude.com`, `anthropic.com`, or their subdomains are mapped to an address (changes connection targets); `warn` when related Claude/telemetry domains are mapped; `pass` when no relevant domain matches; `unverified` when the file is missing, unreadable, not a regular file (for example a pipe or device), or larger than 16 MiB (with a reason). A UTF-8 BOM is supported; lines whose first column is not a valid IPv4 or IPv6 address (IPv6 may include `%scope`) are ignored; aliases, inline comments, and case are handled |
| Privacy/telemetry flags (`telemetry_env`) | Both | Non-failing read-only check emitting only key names, booleans, and counts, never values. `pass` when all 8 recommended flags are effective and no warning applies; `warn` otherwise. Non-string values (including null) are listed by key and warned as unverifiable. See [Client behavior](#5-client-behavior) for variable semantics and `claude remote-control` |
| Base URL (`anthropic_base_url`) | Both | Checks `ANTHROPIC_BASE_URL` in settings `env` and the shell environment. Settings env overrides shell exports for CLI sessions, while the Claude Desktop launch environment takes precedence; differing source categories are reported and any non-official source warns. An explicit empty string in settings cancels the shell export and is treated as unset; missing or unreadable settings with a shell value warn that settings could not be verified. Invalid ports, internal whitespace, backslashes, and control characters are `invalid`; only domain category (`official`, `third_party`, `loopback`, `invalid`, `unset`) is emitted, never the full URL, hostname, or credentials |
| Stale CLI versions (`stale_versions`) | Both | Non-failing read-only scan of `~/.local/share/claude/versions/` for stale unlinked binaries (`pass` when none found, `warn` when older unlinked versions remain) |
| Live probe: `claude.ai/cdn-cgi/trace` | Both | Isolated `curl -q --noproxy '' --proxy http://127.0.0.1:17896` returns valid 2-letter `loc=` and `tls=TLSv1.3` |
| Live probe: `api.anthropic.com/v1/models` | Both | Isolated proxy probe returns HTTP `401` (reachable without credentials) |
| Live probe: `siftscience.com` | Both | Isolated proxy probe returns HTTP `200`, `301`, or `302` |

The optional checks `default_proxy_ports`, `claude_desktop_bundle`, `claude_sentry_cache` and `claude_duet_widget` report `warn` for observations and `skip` for unavailable tools or absent inputs. Neither status changes a passing exit code. The listener inventory runs on TCP socket metadata. If macOS netstat returns no inventory, the required dedicated listener check may still pass with a loopback TCP handshake, while the default-port inventory is skipped. The Sentry check reports counts and file presence without showing cached values. See the [privacy guide](local-privacy.md#sentry-cache-and-duet-widget).


## 2. Real Browser Egress Check

CLI probes cannot inspect browser WebRTC UDP candidates or browser-level IPv6 leaks. Open the following page in a real browser explicitly routed through `127.0.0.1:17896`:

- **Clash Party:** any real browser routed through your Clash Party profile (`clash-party.pac` includes `net.coffee`).
- **FlClash:** use `Claude Browser.app` (or a browser explicitly confirmed on `127.0.0.1:17896`). `flclash-relay.js` does not include `net.coffee` and does not match regular Chrome, so opening it in your regular browser may test your everyday exit instead; verify Claude Desktop's TUN hits separately in FlClash's Connections log.

- `https://ip.net.coffee/claude/`

Verify all five indicators on the page:

1. Egress IP belongs to your intended supported region and clean residential exit.
2. Trust Score is clean (no datacenter/abuse flag).
3. DNS resolver matches the proxy exit region (no local ISP DNS leak).
4. WebRTC UDP does not expose your local ISP public IP.
5. IPv6 is either disabled or exits cleanly through the same supported region.

## 3. Fail-Closed Negative Test

To verify that fail-closed protection triggers on outage without direct leakage:

1. Under Clash Party, temporarily disconnect or disable all nodes in `<YOUR_CLAUDE_FAIL_CLOSED_GROUP>` (or stop Clash Party). Under FlClash, click **Block** in `Claude Route.app`.
2. Run an isolated proxy probe (using `-q` first to ignore `~/.curlrc` and `--noproxy ''` to prevent `NO_PROXY` bypass):

```sh
curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://api.anthropic.com/v1/models
```

3. Confirm the request fails cleanly (connection refused or proxy error) and does not return a direct response.
4. Restore your nodes, restart Clash Party, or pick a route in `Claude Route.app` again, then re-run `./scripts/audit_claude_ip.sh`.

## 4. Two Known macOS Diagnostic Differences

When running manual checks or the optional third-party diagnostic `npx claude-leak-check` ([Ajax-1/claude-leak-check](https://github.com/Ajax-1/claude-leak-check)), keep these two macOS behaviors in mind:

### Issue 1: Non-root `lsof` cannot see port `17896`

- **Cause**: Clash Party's TUN helper runs `mihomo` as `root`. Non-root `lsof -i :17896` (commonly run manually or by custom diagnostic scripts) cannot list `root`-owned sockets on macOS and returns empty output.
- **How to verify**: use `netstat -an -p tcp | grep 17896` (as both `audit_claude_ip.sh` and `claude-leak-check` `0.1.3`/`0.2.0` do on macOS). Seeing `127.0.0.1.17896 ... LISTEN` confirms the listener is active.

### Issue 2: Fake-IP ending in `.0` diverges under `route -n get`

- **Cause**: Clash Party's Fake-IP pool (`198.18.0.0/15`) can allocate valid host addresses whose last octet is `.0` (for example, `198.18.4.0`). On macOS, `route -n get 198.18.4.0` resolves to a non-`utun` interface while `route -n get 198.18.4.1` resolves to `utun`, which demonstrates the `.0`-address diagnostic divergence for those two lookups.
- **How to verify actual routing**:
  - Inspect the OS routing table (`netstat -rn`) for `198.18` / `utun` entries and observe real Claude Desktop / browser connections in Clash Party's live Connections log to confirm Fake-IP/TUN capture.
  - Verify the dedicated proxy chain separately with `curl -q --silent --show-error --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 https://claude.ai/cdn-cgi/trace` (proves the `127.0.0.1:17896` listener chain, independent of Fake-IP/TUN).
  - Verify end-to-end browser egress at `https://ip.net.coffee/claude/`.

## 5. Client Behavior

| Variable or behavior | Actual effect | Official docs |
|---|---|---|
| `DISABLE_TELEMETRY` | Any non-empty value opts out; `0` or `false` still turns telemetry off. | [env-vars](https://code.claude.com/docs/en/env-vars) |
| `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` | Any non-empty value disables nonessential traffic; `0` or `false` still disables it. | [env-vars](https://code.claude.com/docs/en/env-vars) |
| `DISABLE_ERROR_REPORTING` | Any non-empty value opts out; `0` or `false` still turns error reporting off. | [env-vars](https://code.claude.com/docs/en/env-vars) |
| `DO_NOT_TRACK` | Standard boolean; `0`, `false`, `no`, or `off` leaves telemetry on. | [env-vars](https://code.claude.com/docs/en/env-vars) |
| `DISABLE_AUTOUPDATER`, `DISABLE_GROWTHBOOK`, `DISABLE_FEEDBACK_COMMAND` | Standard booleans; set `1` (or `true`/`yes`/`on`) to disable; `0` or `false` leaves the feature on. | [env-vars](https://code.claude.com/docs/en/env-vars) |
| `ANTHROPIC_BASE_URL` on a non-Anthropic host | Nonessential telemetry, feature-flag, and version-check traffic still goes outside the gateway path; set `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` to stop it. | [llm-gateway-connect](https://code.claude.com/docs/en/llm-gateway-connect), [network-config](https://code.claude.com/docs/en/network-config) |
| `includeGitInstructions` / `CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS` | `includeGitInstructions: false` or `CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS=1` removes built-in commit/PR instructions and the git status snapshot; the environment variable takes precedence. | [settings-reference](https://code.claude.com/docs/en/settings-reference), [env-vars](https://code.claude.com/docs/en/env-vars) |
| `claude remote-control` | Unavailable with variables that disable nonessential traffic or feature flags (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `CLAUDE_CODE_DISABLE_FEATURE_FLAGS`, `DISABLE_GROWTHBOOK`) or a non-Anthropic `ANTHROPIC_BASE_URL`; see [architecture-and-layers.md](architecture-and-layers.md#claude-remote-control-trade-off) for `DISABLE_TELEMETRY`/`DO_NOT_TRACK` versions and Trusted Devices. | [remote-control](https://code.claude.com/docs/en/remote-control) |
| `CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS` | Not documented in official env-vars docs; the audit keeps conservative `1`/`true` behavior. | [env-vars](https://code.claude.com/docs/en/env-vars) |

## 6. Network-Layer Protection Boundary

The network layer controls where Claude connects and checks local configuration, but it does not inspect or remove data sent inside allowed requests. See [architecture-and-layers.md](architecture-and-layers.md#network-layer-boundary) for the full boundary, platform limits, and `includeGitInstructions` options.
