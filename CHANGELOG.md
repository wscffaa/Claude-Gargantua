# Changelog

All notable changes to `Claude-Gargantua` (formerly `claude-ip-shield`) are documented in this file. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- FlClash can now reach the dedicated core through a local PAC file with LuLu, as an alternative to TUN. `setup.sh pac-install` serves the existing PAC template on `127.0.0.1:10000`, and `pac-remove` refuses to run while macOS still uses it.
- `audit_claude_ip.sh --desktop-path auto|tun|pac`. The JSON schema and exit codes are unchanged.
- `Claude Route.app` shows the current path, the country Claude sees, and timeouts separately from failures. It opens as a window when the menu bar hides its icon.
- README screenshots of the menu app and a masked exit check, and instructions for choosing FlClash routes by hand.

### Fixed

- The audit reported a failure for FlClash setups that use a PAC file and the strict LuLu rules. The guides described TUN as the only path for Claude Desktop.

## [1.5.1] - 2026-12-28

### Fixed

- Detect `umber-finch.bin` on disk and inside Claude Desktop's `app.asar` directory index. The read-only audit reports unverifiable indexes as warnings and preserves the existing JSON schema and exit codes.

## [1.5.0] - 2026-12-28

### Added

- Read-only warnings for common proxy listeners, Claude Desktop bundle version and `umber-finch.bin`, Sentry cache presence and counts, and Claude Duet widget status. The audit schema and exit codes are unchanged.
- A bilingual [migration and privacy guide](skills/claude-ip-shield/references/local-privacy.md) for dual listeners, official privacy settings, signed macOS builds, and data handling before submission.

### Changed

- Aligned the Claude verification and FCM domain rules across Clash Party, FlClash, PAC and Shadowrocket. Local CIDR exceptions come before public STUN rejection. FlClash's default private core template uses the exclusive primary and backup chain behind its manual Block switch. Existing private node files remain usable. mihomo v1.19.34 retries the dedicated primary when every probe fails. A down primary fails the dial, and the FlClash Block switch rejects unconditionally.
- Linked the Clash Party PAC general route to `%mixed-port%`, with `17890` for static copies, and kept the dedicated route on `17896`.
- Registered the bilingual v1.5.0 release notes and guide in the 64-file Option B export. The release workflow includes the Markdown notes in the downloadable, checksummed assets. A rerun verifies the five published files and release body byte for byte.

### Fixed

- Resolve macOS `netstat`, `scutil` and `pluginkit` directly from system paths. Use the platform-specific `netstat` flags and retain the loopback handshake fallback if no socket inventory is available.

## [1.4.0] - 2026-12-27

### Added

- Added a read-only `hosts_file` check to `audit_claude_ip.sh` (`--hosts-file` / `AUDIT_HOSTS_FILE`, default `/etc/hosts`): rewrites of core domains (`claude.ai`, `claude.com`, `anthropic.com`) or their subdomains fail because they can change connection targets, related Claude/telemetry domain rewrites warn, a missing or unreadable hosts file reports `unverified` instead of passing, and lines whose first column is not a valid IPv4 or IPv6 address (IPv6 may include `%scope`) are ignored.
- Extended `telemetry_env` with warnings for `0`/`false` telemetry flag values (no values echoed) and added `anthropic_base_url`, which reports only the domain category when `ANTHROPIC_BASE_URL` targets a third-party or loopback endpoint and omits the full URL.
- Documented the network-layer protection boundary (what proxy, DNS, and firewall layers can and cannot protect), the `includeGitInstructions` setting and `CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS` environment variable, and Claude Code `v2.1.358` telemetry behavior across README, SAFETY, and skill references.
- Unified Clash Party and FlClash into a single four-layer macOS design (`Layer 1`: choose Clash Party or FlClash on `127.0.0.1:17896`; `Layer 2`: identical 6 `~/.claude/settings.json` keys; `Layer 3`: LuLu passive mode or `pf`; `Layer 4`: read-only audit with `--client auto|clash-party|flclash`), including the FlClash implementation (`skills/claude-ip-shield/flclash/`, `references/flclash.md`, `tests/test_flclash.py`, contributed by `@lucasmen9527` in PR #10 and not tested on real hardware by the maintainer), expanded `flclash-relay.js` to match all 6 process/path rules and 14 domain suffixes (omitting STUN port rules because the relay has `udp: false`) with an offline parity test, and registered `.github/release-notes/v1.4.0.md` in the Option B public-release manifest (61 files total). Public CI with pinned `mihomo` `v1.19.34`, `FLCLASH_LIVE_PORT_TESTS=1`, and explicit required-test-ID verification runs these tests on Ubuntu and macOS.

### Fixed

- Hardened the new audit checks: `hosts_file` handles a UTF-8 BOM, reports non-regular files and files over 16 MiB as `unverified` with a reason, and scans only lines with a valid IPv4 or IPv6 first column; `anthropic_base_url` rejects invalid, out-of-range, or empty ports, internal whitespace, backslashes, and control characters as `invalid`, reports settings-versus-shell categories and settings precedence, treats an explicit empty settings string as unset, and warns when settings cannot be read; `telemetry_env` lists non-string values (including null) by key as unverifiable; and false-value warnings state `0`, `false`, `no`, or `off` without echoing the actual value.
- Corrected `claude remote-control` guidance in audit output and documentation: `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `CLAUDE_CODE_DISABLE_FEATURE_FLAGS`, `DISABLE_GROWTHBOOK`, and a non-Anthropic `ANTHROPIC_BASE_URL` make it unavailable, while `DISABLE_TELEMETRY` or `DO_NOT_TRACK` alone remain compatible on Claude Code v2.1.283+ (Desktop app v2.1.304+) unless Trusted Devices is required.
- Rejected all UDP (not only UDP/443 on two processes) for every matched Claude process and domain before the group rules in both `templates/clash-party-override.js` and `templates/clash-party-override.yaml` so `mihomo` cannot skip a non-UDP Claude outbound into everyday proxy rules.
- Hardened the FlClash scripts:
  - Added `153.61.224.0/22` to both `flclash-relay.js` and `killswitch.sh`.
  - `setup.sh install` accepts only a node file with one listener on `127.0.0.1:17896`, `external-controller-unix: control.sock` as the only controller, and a static `select` group that starts with `REJECT`. It refuses LaunchAgent plists it did not write and a `control.sock` that is not a socket.
  - `setup.sh install` changes the Claude Code settings last, after the core owns the port and answers a SOCKS5 greeting. It replaces the file atomically after a backup, and stops if the file changed in the meantime. An install that fails earlier restores the previous apps and services, and keeps the snapshots if something cannot be restored.
  - A first install must start on `REJECT`. A reinstall keeps the last selected route.
  - `setup.sh check` reports a loaded core that is not listening as `stopped`, so running `install` again can repair it.
  - `setup.sh uninstall` waits until both services are unloaded and the core has released the port. It ignores errors that `launchctl bootout` reports while a service is still shutting down, and is not blocked by another program on the port when the core was not running.
  - `killswitch.sh status` succeeds only if `pf` is enabled, outbound traffic reaches the script's anchor, and the anchor holds exactly the script's rules.
- Updated `audit_claude_ip.sh` for FlClash: `claude_desktop_log` is observation-only (never fails on `(direct)`), LuLu checks distinguish confirmed full-traffic Desktop blocks (`fail`) from partial/unrecognized rule shapes (`unverified`), and an orphaned `local.claude-egress.core.plist` without `FlClash.app` produces an explicit conflict warning.
- Fixed `SKILL.md` frontmatter YAML quoting (`description: >-`), aligned switching order across guides (quit clients before removing old protection), and updated `SAFETY.md` / `SAFETY.zh.md`, `README.md` / `README.zh.md`, `docs/architecture.md` / `docs/architecture.zh.md`, and architecture SVGs for accurate FlClash scope, backup filenames, `REJECT` ordering, browser check instructions, shared-domain TCP impact, and Direct-mode leakage risk.
- Raised the audit's loopback fallback probe timeout from 2 to 8 seconds. A busy Mac can take about 3 seconds to connect to a healthy listener, which was reported as a missing listener.

### Changed

- `telemetry_env` now treats any non-empty value of `DISABLE_TELEMETRY`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, and `DISABLE_ERROR_REPORTING` as effective, accepts `1`/`true`/`yes`/`on` for standard booleans, and warns without echoing values when values such as `0` or `false` are used; `schemaVersion` remains `1` and exit codes remain `0`/`1`/`2`/`3`.

## [1.3.0] - 2026-12-24

### Added

- Backported community-contributed opt-in Windows CLI egress example (`examples/windows-cli/`, PR #5 by `@GHOSTAWOPS`, sing-box AnyTLS on `127.0.0.1:17896` + transactional WFP filter for native `claude.exe`) and registered all 5 files plus `.github/release-notes/v1.3.0.md` in the Option B public-release manifest (52 files total).
- Upgraded `release-overlay/.github/workflows/release.yml` to support `workflow_dispatch` with strict SemVer validation, build deterministic release assets (`claude-gargantua-skill-<ref>.tar.gz`, `shadowrocket-iphone.conf`, `claude-gargantua-windows-cli-<ref>.zip`, and verified `SHA256SUMS.txt`), publish bilingual release notes from `.github/release-notes/<ref>.md`, and enforce idempotent draft-safe publishing with a SemVer `latest` guard.

### Changed

- Updated `README.md` and `README.zh.md` with a pain-point-first opening, a 3-tier Platform Support Matrix (macOS Primary, iPhone Shadowrocket Companion, Windows CLI Community Experimental), quick links, direct release asset pointers, and refreshed comparison notes.
- Removed the outdated `macOS Only` hero pill from `.github/assets/hero-dark.svg` and `.github/assets/hero-light.svg`, updated `.github/social-preview.png` (`MACOS · IPHONE · WINDOWS CLI`) and `.github/assets/architecture-{dark,light}.svg` (`MACOS PRIMARY`), and aligned repo-level platform descriptions across `.claude-plugin/`, `SECURITY.md`, `release-overlay/`, and `docs/architecture*.md`.

## [1.2.2] - 2026-12-24

### Fixed

- Fixed the remaining `listener` false `FAIL` in `skills/claude-ip-shield/scripts/audit_claude_ip.sh` when the script is spawned as a child process of Homebrew `python3` (`/opt/homebrew/bin/python3`), where `/usr/sbin/netstat -an -p tcp` still exits `0` with `0` bytes even in the outer shell. When `netstat` exits `0` with empty stdout, the audit now runs a read-only loopback TCP connect probe on `127.0.0.1:<port>` to distinguish a real `LISTEN` socket (`method: "tcp_connect_fallback"`) from an unreachable port (`reason: "empty_output"`).

### Added

- Expanded `templates/clash-party.pac`, `templates/clash-party-override.yaml`, and `templates/clash-party-override.js` with 8 verification, Turnstile, support, and CLI telemetry domains (`challenges.cloudflare.com`, `arkoselabs.com`, `datadoghq.com`, `statsig.com`, `statsigapi.net`, `growthbook.io`, `intercom.io`, `intercom.com`; 26 PAC domains total) while keeping `mcp.stripe.com` pinned without breaking unrelated Stripe traffic. `audit_claude_ip.sh` emits `WARN` (not `FAIL`) when an older valid 18-domain PAC omits these 8 domains and `PASS` when all 26 are present.
- Added two non-breaking read-only checks to `audit_claude_ip.sh` (`pass`/`warn` only, zero secret values printed): `telemetry_env` (checks the 8 recommended privacy/telemetry env flags in `~/.claude/settings.json` strictly as `"1"`/`"true"`) and `stale_versions` (`--claude-versions-dir`, scans `~/.local/share/claude/versions/` for stale unlinked binaries).
- Added a sanitized **iPhone Shadowrocket companion solution** covering both the **Claude iOS App** and **Claude Duet (`Aibo`) iOS App**: `skills/claude-ip-shield/templates/shadowrocket-iphone.conf` (`ipv6 = false`, `block-quic = all-proxy`, `udp-policy-not-supported-behaviour = REJECT`, `🔒 Anthropic` `fallback -> REJECT`, verification/telemetry/Stripe/OAuth/FCM/STUN pinning, non-Claude AI separation) and `skills/claude-ip-shield/references/iphone-shadowrocket.md` (with explicit iOS vs. macOS security boundary noting iOS lacks a LuLu-style per-app kernel firewall).
- Documented Claude Code `v2.1.358` verification findings (no literal or XOR-91 `Asia/Shanghai` prompt steganography found; standard Datadog, event logging, GrowthBook, `device_id`, and `Intl.DateTimeFormat().resolvedOptions().timeZone` remain; `claude remote-control` requires telemetry enabled) and guidance on keeping P2P STUN and non-Claude AI tools off the dedicated residential group.

## [1.2.1] - 2026-12-21

### Fixed

- Fixed a false `FAIL` on the `listener` check in `skills/claude-ip-shield/scripts/audit_claude_ip.sh` when running under Homebrew `python3` on macOS, where `subprocess.run(["netstat", "-an", "-p", "tcp"])` could silently return `0` bytes with exit code `0`. The script now captures loopback `LISTEN` lines from `netstat` in the outer shell, falls back cleanly when needed, and distinguishes `command_not_found`, `command_failed`, `empty_output`, and `no_matching_socket` in JSON details, with regression tests in `tests/test_audit_claude_ip.py`.

### Changed

- Rewrote README, SAFETY, architecture docs, skill guides, hero SVGs, and `.github/social-preview.png` into plain, direct engineering prose in both English and Chinese (replacing the em-dash tagline and promotional phrasing while preserving all technical and security contracts).

## [1.2.0] - 2026-12-21

### Changed

- Rebranded the public release to **`Claude-Gargantua`** (`https://github.com/wscffaa/Claude-Gargantua`) with Interstellar obsidian + golden-amber visual identity: wide hero banner (`.github/assets/gargantua-banner.jpg`), refreshed dark/light `<picture>` hero SVGs (`hero-dark.svg`, `hero-light.svg`), 512×512 `.claude-plugin/icon.png`, and deterministic 1280×640 `.github/social-preview.png`.
- Updated native Claude Code plugin marketplace identifiers to marketplace `claude-gargantua` and plugin `gargantua` (`/plugin marketplace add wscffaa/Claude-Gargantua` + `/plugin install gargantua@claude-gargantua`) while respecting Anthropic's reserved `claude-` plugin prefix rule.
- Positioned `Claude-Gargantua` explicitly as the **macOS Only · No-VM Native Route** alongside an objective comparison row for [Lee-xeo/Claude-Cage](https://github.com/Lee-xeo/Claude-Cage) (cross-platform Debian 13 VM workbench) in `README.md` and `README.zh.md`.
- Preserved the `skills/claude-ip-shield/` directory path, `skills/claude-ip-shield/scripts/audit_claude_ip.sh` entrypoint, and `schemaVersion: 1` JSON schema for full backward compatibility with v1.0–v1.1 callers.

### Added

- Public-safe `THIRD_PARTY_NOTICES.md` (`release-overlay/THIRD_PARTY_NOTICES.md`) included in Option B public exports to satisfy `public-release-readiness --profile flagship`.

## [1.1.0] - 2026-12-21

### Added

- Generic fail-closed Clash Party PAC template (`skills/claude-ip-shield/templates/clash-party.pac`, served at `http://127.0.0.1:10000/pac`) keeping loopback/private networks `DIRECT` while routing 18 Anthropic, Claude Desktop, Claude Duet, OAuth, compliance, and FCM endpoints strictly to `PROXY 127.0.0.1:17896` with zero `DIRECT` fallback.
- Full macOS coverage for **Claude Duet** (`/Applications/Claude Duet.app/Contents/MacOS/Aibo`, `com.anthropic.aibo.macOS`, `Q6L2SF6YDW`) across Clash Party overrides (`Aibo` QUIC block + process route), `lulu-rules.template.json`, and `audit_claude_ip.sh`.
- Read-only `pac` (`--pac-port`, `--pac-url`, `--pac-file`, macOS `scutil --proxy`) and optional `claude_desktop_log` (`--claude-log`, `[bootPreconnect]` mode + `ERR_INVALID_HANDLE` counter) checks in `audit_claude_ip.sh`, plus deterministic offline unit tests in `tests/test_audit_claude_ip.py`.
- Dedicated `SAFETY.md` and `SAFETY.zh.md` operational safety and rollback boundaries (separate from `SECURITY.md` and `CODE_OF_CONDUCT.md`).
- Flagship README redesign with copyable AI Agent prompt, harmonized `flat-square` badges, Discussions link, and dual-theme SVG showcase cards (`claude-family-{dark,light}.svg`, `before-after-pac-{dark,light}.svg`).

### Fixed

- Documented and audited the surgical LuLu `127.0.0.1:10000 -> Allow` root fix for `com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, and `com.anthropic.aibo.macOS` when `allowLocalHost=false` is combined with Clash Party system PAC, preventing `Claude.app` from falling back to `(direct)` and failing with `net::ERR_INVALID_HANDLE` (`errorCode: -5`) without widening external access or touching `com.anthropic.claude-code`.

### Changed

- Bumped `actions/setup-node` in CI and Release workflows from `v7.0.0` to `v7.2.0` (`8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce`, aligned with Dependabot PR #1).

## [1.0.0] - 2026-12-08

### Added

- Cross-host **macOS Only** Agent Skill (`skills/claude-ip-shield/SKILL.md`) with progressive-disclosure references for four-layer fail-closed IP leak protection (`Clash Party` + `LuLu v4.6.0+ passive mode`).
- Generic Clash Party overrides (`clash-party-override.js` with static `config.proxies` validation and explicit `[]` lockdown mode; `clash-party-override.yaml` with Clash Party v2.0.5 `+listeners`/`+proxy-groups`/`+rules` prepend syntax and `empty-fallback: REJECT`).
- Claude Code CLI proxy-pinning template (`claude-settings.env.json`) and LuLu v4.6.0+ reference rule specification (`lulu-rules.template.json`) covering all five Anthropic PBC (`Q6L2SF6YDW`) `codesign` identities (`com.anthropic.claudefordesktop`, `com.anthropic.claudefordesktop.helper`, `com.anthropic.claude-code`, `ShipIt`, `chrome_crashpad_handler`) plus two block-only directory fallbacks.
- Pure read-only audit script (`skills/claude-ip-shield/scripts/audit_claude_ip.sh`) with native binary/XML `NSKeyedArchiver` LuLu decoding, strict output sanitization, isolated `curl -q --noproxy ''` probes, exit codes `0`/`1`/`2`/`3`, and `schemaVersion: 1` JSON output.
- Native Claude Code plugin marketplace manifests (`.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`), dark/light SVG visual assets, reproducible terminal audit demo GIF, and isolated Python unit test suite (`tests/test_audit_claude_ip.py`).
