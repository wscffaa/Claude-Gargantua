# Four-Layer Architecture & Hardening Guide

This reference details the shared four-layer contract and the **Clash Party + LuLu** configuration (`skills/claude-ip-shield/`). For **FlClash** Layer 1 (`flclash/`) and Layer 3 (`pf`) details, see [flclash.md](flclash.md). Back up every existing file, show the exact diff, and confirm with the user before applying any layer.

## Layer 1: Clash Party Dedicated Listener & `REJECT` Fallback

Clash Party (mihomo core) supports JavaScript Overrides and YAML Overrides. Using a dedicated `listeners` entry pinned to a `fallback` proxy group isolates Claude traffic from Clash Party's global mode selector (Rule, Global, or Direct).

### Key design properties

- Dedicated loopback listener: `name: claude-only`, `type: mixed`, `port: 17896`, `listen: 127.0.0.1`, `udp: false`, `proxy: "<YOUR_CLAUDE_FAIL_CLOSED_GROUP>"`. Setting `udp: false` prevents UDP/QUIC bypass on the dedicated port, and binding `proxy:` directly makes the listener immune to switching Clash Party to Direct or Global mode.
- Fail-closed `fallback` group: place your clean supported-region residential proxy nodes first, strip `DIRECT`, set `empty-fallback: REJECT` for supported mihomo builds, and always end `proxies` with `REJECT`. When all configured nodes are unavailable, requests fail rather than leaking over a direct ISP interface. If every health check fails, mihomo keeps using the first entry, so list `DIRECT` nowhere. To put Claude in explicit lockdown mode, set `CLAUDE_PROXIES = []` in `clash-party-override.js` to emit `["REJECT"]` only.
- Prepended top rules: prepend rules in this exact order before existing subscription rules:
  1. Reject all UDP for every matched Claude process and domain (`AND,((NETWORK,UDP),(<matcher>)),REJECT`) before the group rules. Because mihomo skips a matched outbound that does not support UDP and continues evaluating later rules, rejecting only UDP/443 on two processes would let other matched UDP (for example from a browser, `Claude Helper`, or the CLI) fall through to everyday proxy rules. Note that the shared verification, support, and telemetry domain UDP rules (`challenges.cloudflare.com`, `arkoselabs.com`, `datadoghq.com`, `statsig.com`, `statsigapi.net`, `growthbook.io`, `intercom.io`, `intercom.com`) carry no process condition, so UDP to those suffixes is rejected for all apps even if the selected node supports UDP.
  2. Route Claude processes and binaries to `<YOUR_CLAUDE_FAIL_CLOSED_GROUP>`: `Claude`, `Claude Helper`, `Aibo` (`Claude Duet.app`), `claude`, `claude.exe` (Homebrew arm64 cask ships the real binary named `claude.exe`), and the Claude Desktop embedded `claude` path regex.
  3. Route all 6 Anthropic core domains (`anthropic.com`, `claude.ai`, `claude.com`, `claudeusercontent.com`, `claudemcpclient.com`, `claudemcpcontent.com`), the 8 verification/telemetry domains (`challenges.cloudflare.com`, `arkoselabs.com`, `datadoghq.com`, `statsig.com`, `statsigapi.net`, `growthbook.io`, `intercom.io`, `intercom.com`), and WebRTC STUN ports (`DST-PORT,3478`, `DST-PORT,19302`) to `<YOUR_CLAUDE_FAIL_CLOSED_GROUP>`.
- STUN port routing and group hygiene: `DST-PORT,3478` and `DST-PORT,19302` match purely by port with no process filter, so they do not exclude non-Claude P2P STUN on their own. Operators who need to keep non-Claude P2P STUN (such as `easytier-core`) off `<YOUR_CLAUDE_FAIL_CLOSED_GROUP>` must prepend explicit process-exclusion rules above those two STUN rules, and keep unrelated AI tools (`codeium`, `cline`, `devin`, `grok`, `x.ai`) off the dedicated residential group. (UDP from already-matched Claude processes or domains is rejected before reaching these port rules.)
- Fail-closed System PAC (`templates/clash-party.pac` at `http://127.0.0.1:10000/pac`):
  - Keep loopback, `localhost`, `.local`, plain hostnames, and RFC1918/link-local/ULA private IPs `DIRECT`.
  - Route all 26 Anthropic, Claude Desktop, Claude Duet, OAuth, verification, telemetry, compliance, and FCM endpoints (`claude.ai`, `claude.com`, `anthropic.com`, `claudeusercontent.com`, `claudemcpclient.com`, `claudemcpcontent.com`, `siftscience.com`, `net.coffee`, `hcaptcha.com`, `accounts.google.com`, `waa-pa.clients6.google.com`, `fcmtoken.googleapis.com`, `firebaseinstallations.googleapis.com`, `firebaselogging.googleapis.com`, `iid.googleapis.com`, `device-provisioning.googleapis.com`, `crashlyticsreports-pa.googleapis.com`, `mcp.stripe.com`, `challenges.cloudflare.com`, `arkoselabs.com`, `datadoghq.com`, `statsig.com`, `statsigapi.net`, `growthbook.io`, `intercom.io`, `intercom.com`) strictly to `PROXY 127.0.0.1:17896` with **zero `DIRECT` fallback**.
  - Stripe note: keep `mcp.stripe.com` pinned in the PAC without forcing all of `stripe.com` through the Claude group (which would disrupt unrelated Stripe traffic); during Claude subscription checkout or billing changes, align `checkout.stripe.com` and `billing.stripe.com` to the same supported region if needed.
  - Route all other traffic to Clash Party's mixed port (`PROXY 127.0.0.1:7890; SOCKS5 127.0.0.1:7890; DIRECT`).

### Applying Layer 1

1. **JavaScript Override (recommended primary)**: copy `templates/clash-party-override.js` into Clash Party → **Override** → **New Local Override (JS)**, replace `CLAUDE_GROUP` and every placeholder in `CLAUDE_PROXIES` with static proxy node names defined under `config.proxies`, bind it to your active profile, and reload Clash Party. The JS override deduplicates listeners, proxy groups, and rules idempotently and throws an Error if any `<YOUR_...>` placeholder remains or if any non-empty `CLAUDE_PROXIES` entry cannot be verified against static `config.proxies` (for `proxy-providers`, configure `use:` explicitly in mihomo).
2. **YAML Override (alternative)**: `templates/clash-party-override.yaml` uses Clash Party v2.0.5+'s native `deepMerge` array-prepend keys (`+listeners`, `+proxy-groups`, `+rules`) and includes `empty-fallback: REJECT` (honored on mihomo builds supporting it) so existing profile arrays are preserved rather than replaced. Before binding it, confirm your profile does not already define a listener on port `17896` or a proxy group with the same name.

## Layer 2: Claude Code CLI Proxy Pinning (`~/.claude/settings.json`)

Pinning the proxy inside `~/.claude/settings.json` ensures user-level Claude Code CLI sessions route through `127.0.0.1:17896`.

1. Back up the existing file first: `cp -a ~/.claude/settings.json ~/.claude/settings.json.bak.$(date +%Y%m%d%H%M%S)` (skip if absent).
2. Merge the `env` block from `templates/claude-settings.env.json` into `~/.claude/settings.json` without removing existing keys:
   - `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy` = `"http://127.0.0.1:17896"`
   - `NO_PROXY`, `no_proxy` = `"localhost,127.0.0.1,::1"` (comma- or space-separated; include both IPv4 and IPv6 loopback, and NEVER include `*`, catch-all TLDs, or any Anthropic domain)
3. **Optional privacy/telemetry flags & `claude remote-control` trade-off**: `audit_claude_ip.sh` also checks 8 optional non-secret privacy env flags (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `DISABLE_AUTOUPDATER`, `DO_NOT_TRACK`, `DISABLE_GROWTHBOOK`, `CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS`, `DISABLE_FEEDBACK_COMMAND`) as a non-failing `telemetry_env` check (`pass` when all 8 are `"1"`/`"true"`, `warn` otherwise). Verified against Claude Code `v2.1.358`: `claude remote-control` explicitly requires telemetry ON and refuses to start if `DISABLE_TELEMETRY`, `DO_NOT_TRACK`, or `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` are set.
4. **Settings precedence**: `~/.claude/settings.json` is user-level configuration. Higher-precedence managed settings, `.claude/settings.local.json`, project `.claude/settings.json`, or exported shell variables (`HTTP_PROXY`, `NO_PROXY`) can override it. The snippet below checks only the current shell environment (without printing secrets or credentials); to verify effective runtime settings inside Claude Code or Claude Desktop itself, inspect `/status` in Claude Code or verify live traffic in Clash Party's Connections log alongside isolated proxy probes:

```sh
python3 -c 'import os; print({k: (os.environ.get(k) == "http://127.0.0.1:17896") for k in ("HTTP_PROXY","HTTPS_PROXY","http_proxy","https_proxy")})'
```

## Layer 3: LuLu Firewall (v4.6.0+) Passive Mode

LuLu operates at the macOS Network Extension layer, reading active policy from `/Library/Objective-See/LuLu/preferences.plist` (and `/Library/Objective-See/LuLu/<currentProfile>/` when a named profile is active).

### Precheck: Disable `allowLocalHost` and Review Global Allowlists

In LuLu v4.6.0, missing `allowLocalHost` defaults to `true`, and both `allowLocalHost` and global allowlists evaluate **before** per-process rules. If `allowLocalHost` remains enabled, `ShipIt`, `chrome_crashpad_handler`, or other Claude binaries can still reach `127.0.0.1:17896` or other local ports despite block rules. Explain this side effect (local loopback connections from other processes remain allowed under passive mode's default allow action, while explicit Claude block rules now govern localhost too) and obtain explicit user approval before setting `allowLocalHost=false` and auditing global allowlists in LuLu Preferences.

### Passive Mode Settings

- `disabled = false`
- `passiveMode = true`
- `passiveModeAction = 0` (allow unmatched non-Claude connections by default so normal macOS apps stay pop-up free; explicit per-binary `*:* -> Block` rules enforce fail-closed blocking on every Claude binary)
- `passiveModeRules = 0` (do not auto-save temporary rules for unmatched apps)
- `allowLocalHost = false` (required so per-process rules govern loopback endpoints)
- `useAllowList = false` (required so global allowlists do not bypass per-process Claude blocks)

### Critical Pitfall: LuLu `allowLocalHost=false` + Clash Party PAC (`127.0.0.1:10000`)

When LuLu sets `allowLocalHost = false` and Clash Party uses macOS System Proxy in PAC mode (`http://127.0.0.1:10000/pac`), LuLu blocks Chromium/Electron/CFNetwork from fetching the local PAC script. Without PAC access, `Claude.app` falls back to `(direct)` (`[bootPreconnect] proxy for https://claude.ai resolved in ... ms (direct)`), hits LuLu's `*:* -> Block` rule, and fails permanently with `net::ERR_INVALID_HANDLE` (`errorCode: -5`).

**Fix (without widening external access):** keep `allowLocalHost = false`, `*:* -> Block`, and `127.0.0.1:17896 -> Allow`, and add an exact `127.0.0.1:10000 -> Allow` rule **ONLY** for the GUI apps that read macOS system PAC (`com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, and `com.anthropic.aibo.macOS` when `Claude Duet.app` is installed). Do **not** add port `10000` to `com.anthropic.claude-code` (CLI reads `HTTP_PROXY`/`HTTPS_PROXY` directly from `~/.claude/settings.json`), `ShipIt`, `chrome_crashpad_handler`, or any directory fallback rule.

### Anthropic PBC (`Q6L2SF6YDW`) Identities + Two Block-Only Directory Fallbacks

`templates/lulu-rules.template.json` is a **reference rule specification and audit baseline** (not a directly importable LuLu native archive, because LuLu v4.6.0 Import/Export uses `NSKeyedArchiver` binary data). Configure these rules in the LuLu UI, then back up/export via LuLu's native Export Rules action:

| Signing Identifier / Path | Binary Path / Scope | Exact `127.0.0.1:17896` | Exact `127.0.0.1:10000` (PAC) | Wildcard `*:*` |
|---|---|---|---|---|
| `com.anthropic.claudefordesktop` | `/Applications/Claude.app/Contents/MacOS/Claude` (`Q6L2SF6YDW`) | Allow | Allow | Block |
| `com.anthropic.claudefordesktop.helper` | `/Applications/Claude.app/Contents/Frameworks/Claude Helper.app/Contents/MacOS/Claude Helper` (`Q6L2SF6YDW`) | Allow | Allow | Block |
| `com.anthropic.aibo.macOS` *(if installed)* | `/Applications/Claude Duet.app/Contents/MacOS/Aibo` (`Q6L2SF6YDW`) | Allow | Allow | Block |
| `com.anthropic.claude-code` | Dynamic via `realpath "$(command -v claude)"` (`Q6L2SF6YDW`) | Allow | None (not needed) | Block |
| `ShipIt` | Claude Desktop Squirrel updater (`Q6L2SF6YDW`) | Block | None (blocked by `*:*`) | Block |
| `chrome_crashpad_handler` | Claude Desktop Crashpad (`Q6L2SF6YDW`) | Block | None (blocked by `*:*`) | Block |
| `/Applications/Claude.app/*` | Directory fallback | None (do NOT add Allow) | None (do NOT add Allow) | Block |
| `$HOME/Library/Application Support/Claude/claude-code/*` | Directory fallback | None (do NOT add Allow) | None (do NOT add Allow) | Block |

> **Critical precedence rule**: NEVER add `127.0.0.1:17896 -> Allow` or `127.0.0.1:10000 -> Allow` on `/Applications/Claude.app/*` or `$HOME/Library/Application Support/Claude/claude-code/*`. LuLu merges directory and signing-identifier candidate rules and prioritizes exact-endpoint matches over wildcard matches, so a directory-level Allow would override wildcard blocks on `ShipIt` and `chrome_crashpad_handler`.

Verify exact signing identifiers on future Claude releases before adding rules:

```sh
codesign -dv --verbose=4 "/Applications/Claude.app/Contents/MacOS/Claude" 2>&1 | grep -E '^(Identifier|TeamIdentifier)='
codesign -dv --verbose=4 "/Applications/Claude.app/Contents/Frameworks/Claude Helper.app/Contents/MacOS/Claude Helper" 2>&1 | grep -E '^(Identifier|TeamIdentifier)='
codesign -dv --verbose=4 "/Applications/Claude Duet.app/Contents/MacOS/Aibo" 2>&1 | grep -E '^(Identifier|TeamIdentifier)='
codesign -dv --verbose=4 "$(realpath "$(command -v claude)")" 2>&1 | grep -E '^(Identifier|TeamIdentifier)='
codesign -dv --verbose=4 "/Applications/Claude.app/Contents/Frameworks/Squirrel.framework/Versions/A/Resources/ShipIt" 2>&1 | grep -E '^(Identifier|TeamIdentifier)='
codesign -dv --verbose=4 "/Applications/Claude.app/Contents/Frameworks/Electron Framework.framework/Versions/A/Helpers/chrome_crashpad_handler" 2>&1 | grep -E '^(Identifier|TeamIdentifier)='
```

> **Human approval required**: on first launch, macOS requires a human click in **System Settings → General → Login Items & Extensions** to enable LuLu's Network Extension. Agents must never attempt to automate or bypass this prompt.

## FAQ

- **Why not Proxifier?** Proxifier conflicts with Clash Party TUN mode, adds redundant proxy overhead, and requires a commercial license. LuLu v4.6.0+ passive mode is free, open-source, and coexists cleanly with Clash Party TUN mode.
- **Can this pattern work on other mihomo-core GUI clients?** Other mihomo-core clients share the same underlying `listeners`, `fallback` (`REJECT`), and rule architecture, though this skill's templates and audit workflow are tested specifically against Clash Party.
- **Why block `ShipIt` and `chrome_crashpad_handler` completely?** Auto-updaters and crash reporters can initiate direct telemetry or download connections outside user proxy settings; blocking them on both `127.0.0.1:17896` and `*:*` prevents unexpected egress while keeping manual updates under user control.
