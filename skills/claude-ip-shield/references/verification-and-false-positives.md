# Verification Checklist & Known False Positives

Run verification after applying or modifying any layer, and periodically after Clash Party, LuLu, or Claude updates.

## 1. Bundled Read-Only Audit Script

Run the bundled script from the skill root:

```sh
./scripts/audit_claude_ip.sh
```

Useful flags:

- `--client auto|clash-party|flclash`: select the client profile explicitly (pass `--client` whenever both Clash Party and FlClash are installed or right after switching).
- `--json`: emit a compact, sanitized machine-readable JSON report (never echoes raw proxy URLs, credentials, `NO_PROXY` hostnames, raw `curl` stderr, raw log lines, or user IPs).
- `--offline`: skip live `curl` probes and live PAC fetch.
- `--port <port>`: audit a custom decimal dedicated proxy port (`1..65535`) instead of `17896`.
- `--pac-port <port>`: audit a custom decimal local PAC port (`1..65535`) instead of `10000`.
- `--pac-url <url>`: override the local PAC URL checked in online mode (default: `http://127.0.0.1:<pac-port>/pac`).
- `--pac-file <path>`: audit a local PAC file directly (works in `--offline` mode too).
- `--settings <path>`: inspect an alternate settings file.
- `--lulu-plist <path>` / `--lulu-rules <path>`: override default `/Library/Objective-See/LuLu/preferences.plist` and active-profile `rules.plist`.
- `--claude-log <path>`: override default `~/Library/Logs/Claude/main.log` for the optional `[bootPreconnect]` / `ERR_INVALID_HANDLE` check.
- `--claude-versions-dir <path>`: override default `~/.local/share/claude/versions` for the read-only `stale_versions` check.

### Exit codes

- `0`: all required checks verified and passed (warnings/skips allowed).
- `1`: one or more required checks failed.
- `2`: invalid CLI arguments.
- `3`: no failures detected, but one or more checks are `unverified` (for example, non-root execution cannot read `/Library/Objective-See/LuLu/rules.plist`; verify rules manually in the LuLu UI).

### Expected pass criteria

| Check | Client | Expected Result |
|---|---|---|
| Installed apps | Both | Selected client (`Clash Party` or `FlClash`), Claude Desktop, and Claude Code CLI detected (`LuLu` required for Clash Party only; `Claude Duet.app` optional; warns on orphaned `local.claude-egress.core.plist` without `FlClash.app`) |
| Dedicated listener | Both | `127.0.0.1:17896` in `LISTEN` state via `netstat -an -p tcp` (falls back to a read-only loopback TCP connect probe on `127.0.0.1:17896` only if `netstat` exits `0` with empty stdout, such as under Homebrew `python3` on macOS) |
| `~/.claude/settings.json` | Both | All 4 proxy keys equal `http://127.0.0.1:17896`; `NO_PROXY`/`no_proxy` cover unported `localhost`, `127.0.0.1`, `::1` with zero `*` or Anthropic domain bypasses |
| LuLu preferences | Clash Party (optional on FlClash) | Clash Party: `disabled=false`, `passiveMode=true`, `passiveModeAction=0`, `passiveModeRules=0`, `allowLocalHost=false`, `useAllowList=false`. FlClash: skipped if absent or disabled |
| LuLu rules (`NSKeyedArchiver`) | Clash Party (optional on FlClash) | Clash Party: decoded active `NSKeyedArchiver` plist verifies all Anthropic `Q6L2SF6YDW` Developer ID keys (`com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, and `com.anthropic.aibo.macOS` when `Claude Duet.app` is installed with both `127.0.0.1:17896` and `127.0.0.1:10000` Allow + `*:*` Block; `com.anthropic.claude-code` with `127.0.0.1:17896` Allow + `*:*` Block only; `ShipIt` and `chrome_crashpad_handler` blocked), 2 block-only directory fallbacks, and zero conflicting external/global `Allow` rules. FlClash: fails only on confirmed Desktop full-traffic block (`*:*` or both `0.0.0.0/0:*` and `::/0:*` without non-local allow); partial or unrecognized rule shapes report `unverified` |
| Fail-closed PAC (`pac`) | Clash Party | macOS `scutil --proxy` PAC enabled at `http://127.0.0.1:10000/pac` (online), all 6 core Anthropic domains routed to `PROXY 127.0.0.1:17896` with zero `DIRECT` fallback, and all 8 recommended verification/telemetry domains present (`warn` if an older valid 18-domain PAC omits them, `pass` when all 26 are present). Skipped under FlClash |
| FlClash runtime (`flclash_runtime`) | FlClash | Always `unverified` (exit `3` only when no other check fails): run `sudo sh flclash/killswitch.sh status` and confirm rule mode, TUN enabled, and `flclash-relay.js` attached to every profile |
| Claude Desktop log (`claude_desktop_log`) | Both (different rule) | Optional read-only tail check on `~/Library/Logs/Claude/main.log`. Clash Party: latest `[bootPreconnect] proxy` line is `(proxied)` (never `(direct)`) and zero recent `ERR_INVALID_HANDLE` errors. FlClash: observation-only (`pass` with `observationOnly: true`, never fails on `(direct)`) |
| Privacy/telemetry flags (`telemetry_env`) | Both | Non-failing read-only check (`pass` when all 8 recommended flags are `"1"`/`"true"`, `warn` otherwise; emits booleans only, never values). Note: `claude remote-control` requires telemetry ON |
| Stale CLI versions (`stale_versions`) | Both | Non-failing read-only scan of `~/.local/share/claude/versions/` for stale unlinked binaries (`pass` when none found, `warn` when older unlinked versions remain) |
| Live probe: `claude.ai/cdn-cgi/trace` | Both | Isolated `curl -q --noproxy '' --proxy http://127.0.0.1:17896` returns valid 2-letter `loc=` and `tls=TLSv1.3` |
| Live probe: `api.anthropic.com/v1/models` | Both | Isolated proxy probe returns HTTP `401` (reachable without credentials) |
| Live probe: `siftscience.com` | Both | Isolated proxy probe returns HTTP `200`, `301`, or `302` |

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

## 5. Claude Code `v2.1.358` Binary Verification Notes (Dec 2026)

Direct inspection of the macOS Claude Code `v2.1.358` binary confirms three practical facts for operators:

- No literal or XOR-91 `Asia/Shanghai` prompt steganography was found in the binary.
- Standard telemetry and environment signals remain present: Datadog intake, `event_logging`, GrowthBook feature evaluation, persistent `device_id`, and standard JavaScript `Intl.DateTimeFormat().resolvedOptions().timeZone`. Keeping verification and telemetry domains (`datadoghq.com`, `statsig.com`, `statsigapi.net`, `growthbook.io`, `challenges.cloudflare.com`, `arkoselabs.com`, `intercom.io`, `intercom.com`) pinned to the same dedicated proxy group avoids split-IP correlation.
- `claude remote-control` explicitly checks telemetry flags and refuses to start when `DISABLE_TELEMETRY`, `DO_NOT_TRACK`, or `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` are set; leave those unset if you use `remote-control`.
