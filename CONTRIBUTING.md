# Contributing to `Claude-Gargantua`

Thank you for helping improve `Claude-Gargantua` (**macOS Primary · iPhone Companion · Windows CLI Example**). Please review our [Code of Conduct](https://github.com/wscffaa/Claude-Gargantua/blob/main/CODE_OF_CONDUCT.md) and [Security Policy](https://github.com/wscffaa/Claude-Gargantua/blob/main/SECURITY.md) before opening an Issue or Pull Request.

## Local Verification

Run the read-only audit script and isolated unit test suite before opening a Pull Request:

```sh
./skills/claude-ip-shield/scripts/audit_claude_ip.sh --offline
bash -n skills/claude-ip-shield/scripts/audit_claude_ip.sh
node --check skills/claude-ip-shield/templates/clash-party-override.js
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_audit_claude_ip -v
```

`tests/test_flclash.py` starts synthetic `mihomo` instances and (when `FLCLASH_LIVE_PORT_TESTS=1`) exercises `setup.sh` against port `17896` with stubbed `launchctl`; run it only in an isolated environment or rely on GitHub-hosted CI.

## Contribution Rules

- Keep scope focused on **macOS (Layer 1: Clash Party or FlClash on `127.0.0.1:17896`; Layer 2: `~/.claude/settings.json`; Layer 3: LuLu v4.6.0+ passive mode or `pf` rules)**; do not add untested proxy clients or Proxifier configurations.
- Never commit API keys, auth tokens, proxy credentials, subscription URLs, real IP addresses, local user paths, or Python bytecode (`__pycache__/`, `*.pyc`).
- Keep `skills/claude-ip-shield/scripts/audit_claude_ip.sh` strictly read-only, preserve the `skills/claude-ip-shield/` path for backward compatibility, and preserve `schemaVersion: 1` JSON compatibility and exit codes `0`/`1`/`2`/`3`.
- Keep all tests isolated inside temporary directories so running tests never modifies host macOS configurations.
