# Changelog

All notable changes to `Claude-Gargantua` (formerly `claude-ip-shield`) are documented in this file. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
