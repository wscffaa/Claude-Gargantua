## Summary

- What changed and why:

## Verification

- [ ] `bash -n skills/claude-ip-shield/scripts/audit_claude_ip.sh`
- [ ] `node --check skills/claude-ip-shield/templates/clash-party-override.js`
- [ ] `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_audit_claude_ip -v` (leave `tests/test_flclash.py` to isolated GitHub-hosted CI with `FLCLASH_LIVE_PORT_TESTS=1`)
- [ ] Confirmed zero API keys, proxy credentials, personal IPs, local paths, or `.pyc` files in diff
