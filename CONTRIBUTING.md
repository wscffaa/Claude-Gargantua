# Contributing to Claude-Gargantua

For a routine bug, describe the platform, client, version, expected result and a small synthetic example. Keep real settings, logs, audit reports, addresses, credentials and subscription URLs out of issues, pull requests and fixtures.

- For a suspected vulnerability, follow [Security](SECURITY.md) before sharing details.
- For harassment or abuse, follow the [Code of Conduct](CODE_OF_CONDUCT.md).
- Before trying configuration changes, review [Safety](SAFETY.md) and the rollback steps.

## Local checks

For documentation changes, run these checks from the repository root with Python 3. They read repository files and require no running client or network access.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_audit_claude_ip.TestPublicDocs -v
git diff --check
```

Keep [English](README.md) and [简体中文](README.zh.md) in sync. Preview both themes at narrow widths, check the text alternative and include a static fallback for motion. For new media, record the source, credit, modifications and permission to redistribute in [Third-party notices](THIRD_PARTY_NOTICES.md).

## Code changes

Keep the audit read-only. Preserve the `skills/claude-ip-shield/` path, `schemaVersion: 1` and exit codes `0`, `1`, `2` and `3`. Test with temporary fixtures. Document the client and platform coverage of your change.

```sh
bash -n skills/claude-ip-shield/scripts/audit_claude_ip.sh
node --check skills/claude-ip-shield/templates/clash-party-override.js
```

Use an isolated runner for the [full test workflow](.github/workflows/test-skill.yml). The audit suite includes a macOS system listener test. The FlClash suite can start local services, run a test browser and use fixed ports. Leave `FLCLASH_LIVE_PORT_TESTS=1` to disposable CI runners.

Running `audit_claude_ip.sh --offline` on a personal machine inspects local files and state. It is optional and unnecessary for a contribution. In your pull request, list the checks you ran and what you left to CI.
