Keep vulnerability details out of public PRs. See the [security policy](https://github.com/wscffaa/Claude-Gargantua/security/policy).

## Summary

- What changed and why:

## Verification

- [ ] `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_audit_claude_ip.TestPublicDocs -v`
- [ ] `bash -n skills/claude-ip-shield/scripts/audit_claude_ip.sh`
- [ ] `node --check skills/claude-ip-shield/templates/clash-party-override.js`
- [ ] Listed checks left to [isolated CI](https://github.com/wscffaa/Claude-Gargantua/actions/workflows/test-skill.yml)
- [ ] Confirmed no credentials, personal data, raw reports, local paths or bytecode in the diff
