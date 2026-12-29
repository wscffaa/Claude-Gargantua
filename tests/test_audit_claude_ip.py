from __future__ import annotations

import http.server
import json
import os
import plistlib
import re
import shlex
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_ROOT = REPO_ROOT / "skills" / "claude-ip-shield"
AUDIT_SCRIPT = SKILL_ROOT / "scripts" / "audit_claude_ip.sh"
TEMPLATES_DIR = SKILL_ROOT / "templates"

ANTHROPIC_LEAF_AUTHORITY = "Developer ID Application: Anthropic, PBC (Q6L2SF6YDW)"
DESKTOP_PAC_IDENTITIES = [
    "com.anthropic.claudefordesktop",
    "com.anthropic.claudefordesktop.helper",
]
CLAUDE_DUET_IDENTITY = "com.anthropic.aibo.macOS"
CLI_PROXY_IDENTITY = "com.anthropic.claude-code"
ALLOW_PROXY_IDENTITIES = DESKTOP_PAC_IDENTITIES + [CLI_PROXY_IDENTITY]
BLOCK_ALL_IDENTITIES = [
    "ShipIt",
    "chrome_crashpad_handler",
]


def dev_id_key(signing_id: str) -> str:
    return f"{signing_id}:{ANTHROPIC_LEAF_AUTHORITY}"


def make_executable(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def build_nskeyed_lulu_rules(rule_specs, xml_uids=False):
    """Build a genuine NSKeyedArchiver object graph matching LuLu v4.6.0 {outerBucket: {rules: [Rule, ...]}} persistence."""
    objects = ["$null"]

    def intern(obj):
        idx = len(objects)
        objects.append(obj)
        return {"CF$UID": idx} if xml_uids else plistlib.UID(idx)

    rule_cls_uid = intern({"$classname": "Rule", "$classes": ["Rule", "NSObject"]})
    dict_cls_uid = intern({"$classname": "NSMutableDictionary", "$classes": ["NSMutableDictionary", "NSDictionary", "NSObject"]})
    arr_cls_uid = intern({"$classname": "NSMutableArray", "$classes": ["NSMutableArray", "NSArray", "NSObject"]})
    rules_key_uid = intern("rules")

    by_key = {}
    for spec in rule_specs:
        group_key = spec.get("groupKey", spec["key"])
        by_key.setdefault(group_key, []).append(spec)

    top_keys = []
    top_vals = []
    for group_key, entries in by_key.items():
        top_keys.append(intern(group_key))
        rule_uids = []
        for spec in entries:
            key_uid = intern(spec["key"])
            addr_uid = intern(spec.get("endpointAddr", "*"))
            port_uid = intern(spec.get("endpointPort", "*"))
            rule_obj = {
                "$class": rule_cls_uid,
                "key": key_uid,
                "endpointAddr": addr_uid,
                "endpointPort": port_uid,
                "action": 1 if spec["action"] == "allow" else 0,
                "disabled": bool(spec.get("disabled", False)),
            }
            if "path" in spec:
                rule_obj["path"] = intern(spec["path"])
            if "signatureIdentifier" in spec:
                rule_obj["signatureIdentifier"] = intern(spec["signatureIdentifier"])
            if "signatureAuthorities" in spec:
                auth_uids = [intern(a) for a in spec["signatureAuthorities"]]
                rule_obj["signatureAuthorities"] = intern({"$class": arr_cls_uid, "NS.objects": auth_uids})
            rule_uids.append(intern(rule_obj))
        rules_arr_uid = intern({"$class": arr_cls_uid, "NS.objects": rule_uids})
        bucket_dict_uid = intern({"$class": dict_cls_uid, "NS.keys": [rules_key_uid], "NS.objects": [rules_arr_uid]})
        top_vals.append(bucket_dict_uid)

    root_uid = intern({"$class": dict_cls_uid, "NS.keys": top_keys, "NS.objects": top_vals})
    return {
        "$version": 100000,
        "$archiver": "NSKeyedArchiver",
        "$top": {"root": root_uid},
        "$objects": objects,
    }


def default_valid_lulu_rule_specs(home_dir: Path, port: int = 17896, pac_port: int = 10000, include_duet: bool = False):
    port_s = str(port)
    pac_port_s = str(pac_port)
    specs = []
    pac_idents = list(DESKTOP_PAC_IDENTITIES) + ([CLAUDE_DUET_IDENTITY] if include_duet else [])
    for ident in pac_idents:
        full_key = dev_id_key(ident)
        specs.append({
            "key": full_key,
            "signatureIdentifier": ident,
            "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
            "endpointAddr": "127.0.0.1",
            "endpointPort": port_s,
            "action": "allow",
        })
        specs.append({
            "key": full_key,
            "signatureIdentifier": ident,
            "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
            "endpointAddr": "127.0.0.1",
            "endpointPort": pac_port_s,
            "action": "allow",
        })
        specs.append({
            "key": full_key,
            "signatureIdentifier": ident,
            "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
            "endpointAddr": "*",
            "endpointPort": "*",
            "action": "block",
        })
    cli_key = dev_id_key(CLI_PROXY_IDENTITY)
    specs.append({
        "key": cli_key,
        "signatureIdentifier": CLI_PROXY_IDENTITY,
        "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
        "endpointAddr": "127.0.0.1",
        "endpointPort": port_s,
        "action": "allow",
    })
    specs.append({
        "key": cli_key,
        "signatureIdentifier": CLI_PROXY_IDENTITY,
        "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
        "endpointAddr": "*",
        "endpointPort": "*",
        "action": "block",
    })
    for ident in BLOCK_ALL_IDENTITIES:
        full_key = dev_id_key(ident)
        specs.append({
            "key": full_key,
            "signatureIdentifier": ident,
            "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
            "endpointAddr": "127.0.0.1",
            "endpointPort": port_s,
            "action": "block",
        })
        specs.append({
            "key": full_key,
            "signatureIdentifier": ident,
            "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
            "endpointAddr": "*",
            "endpointPort": "*",
            "action": "block",
        })
    specs.append({
        "key": "/Applications/Claude.app/*",
        "path": "/Applications/Claude.app/*",
        "endpointAddr": "*",
        "endpointPort": "*",
        "action": "block",
    })
    cc_wildcard = f"{home_dir}/Library/Application Support/Claude/claude-code/*"
    specs.append({
        "key": cc_wildcard,
        "path": cc_wildcard,
        "endpointAddr": "*",
        "endpointPort": "*",
        "action": "block",
    })
    return specs


class AuditFixtureEnv:
    """Isolated temp fixture tree so tests never touch host macOS configs."""

    def __init__(self, tmp_dir: Path, port: int = 17896, pac_port: int = 10000, netstat_style: str = "macos"):
        self.root = tmp_dir
        self.port = port
        self.pac_port = pac_port
        self.apps_dir = tmp_dir / "Applications"
        self.bin_dir = tmp_dir / "bin"
        self.lulu_dir = tmp_dir / "LuLu"
        self.apps_dir.mkdir()
        self.bin_dir.mkdir()
        self.lulu_dir.mkdir()

        for app in ("Clash Party.app", "LuLu.app", "Claude.app"):
            (self.apps_dir / app).mkdir()

        make_executable(self.bin_dir / "claude", "#!/usr/bin/env sh\necho claude-stub\n")
        make_executable(self.bin_dir / "brew", "#!/usr/bin/env sh\necho brew-stub\n")

        self.settings_path = tmp_dir / "settings.json"
        self.write_settings()

        self.hosts_path = tmp_dir / "hosts"
        self.write_hosts("127.0.0.1 localhost\n::1 localhost\n")

        self.lulu_plist_path = self.lulu_dir / "preferences.plist"
        self.write_lulu_plist()

        self.lulu_rules_path = self.lulu_dir / "rules.plist"
        self.write_lulu_rules(default_valid_lulu_rule_specs(self.root, self.port, self.pac_port))

        self.claude_log_path = tmp_dir / "claude-main.log"
        self.claude_versions_dir = tmp_dir / "claude-versions"
        self.flclash_core_plist_path = tmp_dir / "LaunchAgents" / "local.claude-egress.core.plist"
        self.flclash_pac_plist_path = tmp_dir / "LaunchAgents" / "local.claude-egress.pac.plist"

        self.netstat_stub = self.bin_dir / "netstat-stub"
        self.set_listener_state(listening=True, style=netstat_style)

        self.scutil_stub = self.bin_dir / "scutil-stub"
        self.set_scutil_pac(enabled=True)

        self.sentry_dir = tmp_dir / "sentry"
        self.pluginkit_stub = make_executable(self.bin_dir / "pluginkit-stub", "#!/bin/sh\nexit 0\n")
        self.ps_stub = make_executable(self.bin_dir / "ps-stub", "#!/bin/sh\nexit 0\n")

        self.curl_stub = self.bin_dir / "curl-stub"
        self.set_curl_ok()

    def write_settings(self, extra_env=None, override_env=None):
        env_obj = {
            "HTTP_PROXY": f"http://127.0.0.1:{self.port}",
            "HTTPS_PROXY": f"http://127.0.0.1:{self.port}",
            "http_proxy": f"http://127.0.0.1:{self.port}",
            "https_proxy": f"http://127.0.0.1:{self.port}",
            "NO_PROXY": "localhost,127.0.0.1,::1",
            "no_proxy": "localhost,127.0.0.1,::1",
        }
        if extra_env:
            env_obj.update(extra_env)
        if override_env is not None:
            env_obj = override_env
        self.settings_path.write_text(json.dumps({"env": env_obj}), encoding="utf-8")

    def write_hosts(self, content: str):
        self.hosts_path.write_text(content, encoding="utf-8")

    def write_lulu_plist(
        self,
        disabled=False,
        passive_mode=True,
        passive_action=0,
        passive_rules=0,
        allow_localhost=False,
        include_allow_localhost=True,
        use_allow_list=False,
        allow_list_path=None,
        current_profile=None,
        path=None,
    ):
        payload = {
            "disabled": disabled,
            "passiveMode": passive_mode,
            "passiveModeAction": passive_action,
            "passiveModeRules": passive_rules,
            "useAllowList": use_allow_list,
        }
        if include_allow_localhost:
            payload["allowLocalHost"] = allow_localhost
        if allow_list_path is not None:
            payload["allowList"] = allow_list_path
        if current_profile is not None:
            payload["currentProfile"] = current_profile
        target = path or self.lulu_plist_path
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as fh:
            plistlib.dump(payload, fh, fmt=plistlib.FMT_XML)

    def write_lulu_rules(self, rule_specs, fmt=plistlib.FMT_BINARY, path=None):
        archive = build_nskeyed_lulu_rules(rule_specs, xml_uids=(fmt == plistlib.FMT_XML))
        target = path or self.lulu_rules_path
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as fh:
            plistlib.dump(archive, fh, fmt=fmt)

    def set_listener_state(self, listening: bool, style: str = "macos"):
        if not listening:
            body = "#!/usr/bin/env sh\nprintf 'tcp4 0 0 127.0.0.1.8080 *.* LISTEN\\n'\n"
        elif style == "linux":
            body = f"#!/usr/bin/env sh\nprintf 'tcp 0 0 127.0.0.1:{self.port} 0.0.0.0:* LISTEN\\n'\n"
        else:
            body = f"#!/usr/bin/env sh\nprintf 'tcp4 0 0 127.0.0.1.{self.port} *.* LISTEN\\n'\n"
        make_executable(self.netstat_stub, body)

    def set_scutil_pac(self, enabled: bool = True, pac_url: str | None = None):
        url = pac_url if pac_url is not None else f"http://127.0.0.1:{self.pac_port}/pac"
        flag = "1" if enabled else "0"
        body = (
            "#!/usr/bin/env sh\n"
            f"printf '<dictionary> {{\\n  ProxyAutoConfigEnable : {flag}\\n  ProxyAutoConfigURLString : {url}\\n}}\\n'\n"
        )
        make_executable(self.scutil_stub, body)

    def set_curl_ok(self, pac_body: str | None = None):
        pac_text = pac_body if pac_body is not None else (TEMPLATES_DIR / "clash-party.pac").read_text(encoding="utf-8")
        script = f"""#!/usr/bin/env python3
import sys

argv = sys.argv[1:]
if not argv or argv[0] != "-q":
    sys.stderr.write("missing -q as first arg\\n")
    sys.exit(91)

url = argv[-1]
if url == "http://127.0.0.1:{self.pac_port}/pac":
    if "--noproxy" not in argv or argv[argv.index("--noproxy") + 1] != "*":
        sys.stderr.write("missing --noproxy '*' for PAC fetch\\n")
        sys.exit(94)
    sys.stdout.write({json.dumps(pac_text)})
    if "--write-out" in argv:
        sys.stdout.write("\\n200")
    sys.exit(0)

if "--noproxy" not in argv or argv[argv.index("--noproxy") + 1] != "":
    sys.stderr.write("missing --noproxy ''\\n")
    sys.exit(92)
if "--proxy" not in argv or argv[argv.index("--proxy") + 1] != "http://127.0.0.1:{self.port}":
    sys.stderr.write("missing expected --proxy\\n")
    sys.exit(93)

if "claude.ai/cdn-cgi/trace" in url:
    sys.stdout.write("fl=123f45\\nh=claude.ai\\nip=198.51.100.42\\nloc=US\\ntls=TLSv1.3\\nwarp=off\\n")
elif "api.anthropic.com/v1/models" in url:
    sys.stdout.write("401")
elif "siftscience.com" in url:
    sys.stdout.write("301")
else:
    sys.exit(22)
"""
        make_executable(self.curl_stub, script)

    def env(self, extra_env=None):
        merged = os.environ.copy()
        merged.pop("ANTHROPIC_BASE_URL", None)
        merged.pop("AUDIT_HOSTS_FILE", None)
        merged["PATH"] = f"{self.bin_dir}:{merged.get('PATH', '')}"
        merged["AUDIT_APPS_DIR"] = str(self.apps_dir)
        merged["AUDIT_NETSTAT_CMD"] = str(self.netstat_stub)
        merged["AUDIT_CURL_CMD"] = str(self.curl_stub)
        merged["AUDIT_SCUTIL_CMD"] = str(self.scutil_stub)
        merged["AUDIT_SENTRY_DIR"] = str(self.sentry_dir)
        merged["AUDIT_PLUGINKIT_CMD"] = str(self.pluginkit_stub)
        merged["AUDIT_PS_CMD"] = str(self.ps_stub)
        merged["AUDIT_FLCLASH_CORE_PLIST"] = str(self.flclash_core_plist_path)
        merged["AUDIT_FLCLASH_PAC_PLIST"] = str(self.flclash_pac_plist_path)
        if extra_env:
            merged.update(extra_env)
        return merged

    def run_audit(
        self,
        *extra_args,
        pass_lulu_rules=True,
        lulu_plist_override=None,
        lulu_rules_override=None,
        extra_env=None,
        hosts_file_override=None,
    ):
        cmd = [
            str(AUDIT_SCRIPT),
            "--port",
            str(self.port),
            "--pac-port",
            str(self.pac_port),
            "--settings",
            str(self.settings_path),
            "--lulu-plist",
            str(lulu_plist_override or self.lulu_plist_path),
            "--claude-log",
            str(self.claude_log_path),
            "--claude-versions-dir",
            str(self.claude_versions_dir),
        ]
        if hosts_file_override is not False:
            cmd.extend(["--hosts-file", str(hosts_file_override or self.hosts_path)])
        if pass_lulu_rules:
            cmd.extend(["--lulu-rules", str(lulu_rules_override or self.lulu_rules_path)])
        cmd.extend(extra_args)
        return subprocess.run(cmd, env=self.env(extra_env), capture_output=True, text=True, check=False, timeout=15)


def make_asar(toc: bytes) -> bytes:
    padding = b"\0" * (-len(toc) % 4)
    payload_size = 4 + len(toc) + len(padding)
    return struct.pack("<IIII", 4, 4 + payload_size, payload_size, len(toc)) + toc + padding


class TestAuditClaudeIp(unittest.TestCase):
    def test_no_tracked_python_bytecode(self):
        if (REPO_ROOT / ".git").exists():
            proc = subprocess.run(
                ["git", "-C", str(REPO_ROOT), "ls-files"],
                capture_output=True,
                text=True,
                check=True,
            )
            tracked = proc.stdout.splitlines()
            bytecode = [p for p in tracked if "__pycache__" in p or p.endswith((".pyc", ".pyo", ".pyd"))]
            self.assertEqual(bytecode, [], f"Tracked Python bytecode found: {bytecode}")
        else:
            bytecode = [
                str(p.relative_to(REPO_ROOT))
                for p in REPO_ROOT.rglob("*")
                if p.name == "__pycache__" or p.suffix in (".pyc", ".pyo", ".pyd")
            ]
            self.assertEqual(bytecode, [], f"Python bytecode found in exported tree: {bytecode}")

    def test_happy_path_offline_and_online_with_curl_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            curl_home = Path(tmp) / "curlhome"
            curl_home.mkdir()
            (curl_home / ".curlrc").write_text("header = \"X-Leak: bad\"\n", encoding="utf-8")

            res_off = fx.run_audit("--offline", "--json")
            self.assertEqual(res_off.returncode, 0, res_off.stderr + res_off.stdout)
            data_off = json.loads(res_off.stdout)
            self.assertEqual(data_off["schemaVersion"], 1)
            self.assertEqual(data_off["overall"], "pass")
            self.assertTrue(data_off["offline"])
            self.assertEqual(data_off["counts"]["fail"], 0)
            self.assertEqual(data_off["counts"]["unverified"], 0)
            self.assertEqual(data_off["counts"]["skip"], 8)

            res_on = fx.run_audit(
                "--json",
                extra_env={"NO_PROXY": "*", "no_proxy": "*", "CURL_HOME": str(curl_home)},
            )
            self.assertEqual(res_on.returncode, 0, res_on.stderr + res_on.stdout)
            data_on = json.loads(res_on.stdout)
            self.assertEqual(data_on["overall"], "pass")
            self.assertEqual(data_on["counts"]["fail"], 0)
            self.assertEqual(data_on["counts"]["skip"], 4)
            self.assertNotIn("198.51.100.42", res_on.stdout)

            make_executable(fx.curl_stub, "#!/usr/bin/env sh\nexit 7\n")
            res_down = fx.run_audit("--json")
            self.assertEqual(res_down.returncode, 1)
            self.assertEqual(json.loads(res_down.stdout)["overall"], "fail")

    def test_secret_profile_and_diagnostic_sanitization(self):
        secret_api = "sk-ant-test-DO-NOT-LEAK-99887766"
        secret_proxy_pass = "TOPSECRET_PROXY_PASS_774411"
        secret_host = "corp-secret-host.internal"
        secret_stderr = "CURL_STDERR_SECRET_TOKEN_XYZ"
        secret_trace = "TRACE_BODY_SECRET_TOKEN_ABC"
        secret_profile = "SECRET_PROFILE_MARKER_999"

        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            fx.write_settings(
                extra_env={
                    "ANTHROPIC_API_KEY": secret_api,
                    "HTTPS_PROXY": f"http://user:{secret_proxy_pass}@127.0.0.1:{fx.port}",
                    "NO_PROXY": f"localhost,127.0.0.1,::1,{secret_host}",
                }
            )
            make_executable(
                fx.curl_stub,
                f"#!/usr/bin/env sh\n"
                f"printf '%s\\n' '{secret_stderr}' >&2\n"
                f"printf 'loc={secret_trace}\\n'\n"
                f"exit 0\n",
            )

            for extra in ((), ("--json",)):
                res = fx.run_audit(*extra)
                self.assertEqual(res.returncode, 1)
                combined = res.stdout + res.stderr
                for forbidden in (secret_api, secret_proxy_pass, secret_host, secret_stderr, secret_trace):
                    self.assertNotIn(forbidden, combined)

            # N1: currentProfile marker must NEVER leak across (a) loaded, (b) missing, (c) corrupted profile prefs
            fx.write_settings()
            fx.set_curl_ok()

            # (a) Loaded active profile
            fx.write_lulu_plist(current_profile=secret_profile)
            prof_dir = fx.lulu_dir / secret_profile
            fx.write_lulu_plist(path=prof_dir / "preferences.plist")
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port), path=prof_dir / "rules.plist")
            for extra in (("--offline",), ("--offline", "--json")):
                res = fx.run_audit(*extra, pass_lulu_rules=False)
                self.assertEqual(res.returncode, 0, res.stdout)
                self.assertNotIn(secret_profile, res.stdout + res.stderr)

            # (b) Missing active profile preferences.plist -> unverified (exit 3), zero leak
            (prof_dir / "preferences.plist").unlink()
            for extra in (("--offline",), ("--offline", "--json")):
                res = fx.run_audit(*extra, pass_lulu_rules=False)
                self.assertEqual(res.returncode, 3, res.stdout)
                self.assertNotIn(secret_profile, res.stdout + res.stderr)

            # (c) Corrupted active profile preferences.plist -> fail (exit 1), zero leak
            (prof_dir / "preferences.plist").write_text("not a plist", encoding="utf-8")
            for extra in (("--offline",), ("--offline", "--json")):
                res = fx.run_audit(*extra, pass_lulu_rules=False)
                self.assertEqual(res.returncode, 1, res.stdout)
                self.assertNotIn(secret_profile, res.stdout + res.stderr)

    def test_no_proxy_bypasses_whitespace_and_port_qualified_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # Wildcard bypass must FAIL
            fx.write_settings(extra_env={"NO_PROXY": "localhost,127.0.0.1,::1,*"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # Anthropic domain bypass (including port-qualified) must FAIL
            fx.write_settings(extra_env={"NO_PROXY": "localhost,127.0.0.1,::1,.anthropic.com"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)
            fx.write_settings(extra_env={"NO_PROXY": "localhost,127.0.0.1,::1,anthropic.com:443"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # Missing IPv6 ::1 must FAIL
            fx.write_settings(extra_env={"NO_PROXY": "localhost,127.0.0.1"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # B4-Nit: Port-qualified loopback ONLY must FAIL
            fx.write_settings(extra_env={"NO_PROXY": "localhost:1,127.0.0.1:1,[::1]:1"})
            res_ported = fx.run_audit("--offline", "--json")
            self.assertEqual(res_ported.returncode, 1)
            self.assertIn("missing unported IPv4/IPv6 loopback", res_ported.stdout)

            # Space-separated unported loopback must PASS
            fx.write_settings(extra_env={"NO_PROXY": "localhost 127.0.0.1 ::1", "no_proxy": "localhost 127.0.0.1 [::1]"})
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 0)

    def test_settings_missing_malformed_and_invalid_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            fx.settings_path.write_bytes(b"\xff\xfe\x00\x01")
            res_utf8 = fx.run_audit("--offline", "--json")
            self.assertEqual(res_utf8.returncode, 1)
            self.assertNotIn("Traceback", res_utf8.stderr + res_utf8.stdout)
            self.assertEqual(json.loads(res_utf8.stdout)["overall"], "fail")

            fx.settings_path.write_text("{bad json", encoding="utf-8")
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            fx.settings_path.unlink()
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

    def test_linux_netstat_format_and_listener_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp), netstat_style="linux")
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 0)

            fx.set_listener_state(listening=False)
            res_down = fx.run_audit("--offline", "--json")
            self.assertEqual(res_down.returncode, 1)
            listener_chk = next(c for c in json.loads(res_down.stdout)["checks"] if c["id"] == "listener")
            self.assertEqual(listener_chk["details"].get("reason"), "no_matching_socket")

    def test_netstat_empty_stdout_command_error_and_outer_shell_capture(self):
        # Grab a guaranteed unbound ephemeral port for the empty-stdout failure test.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe_sock:
            probe_sock.bind(("127.0.0.1", 0))
            unbound_port = probe_sock.getsockname()[1]

        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp), port=unbound_port)

            # 1. Simulated empty-stdout netstat (exit 0, 0 bytes) on unbound port -> distinct empty_output reason
            make_executable(fx.netstat_stub, "#!/usr/bin/env sh\nexit 0\n")
            res_empty = fx.run_audit("--offline", "--json")
            self.assertEqual(res_empty.returncode, 1)
            chk_empty = next(c for c in json.loads(res_empty.stdout)["checks"] if c["id"] == "listener")
            self.assertEqual(chk_empty["status"], "fail")
            self.assertEqual(chk_empty["details"].get("reason"), "empty_output")
            self.assertIn("empty output", chk_empty["summary"])

            # 1b. Simulated empty-stdout netstat (exit 0, 0 bytes) WITH a real loopback LISTEN socket
            # (reproduces Homebrew python3 child-process netstat behavior on macOS) -> PASS via tcp_connect_fallback
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listen_sock:
                listen_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listen_sock.bind(("127.0.0.1", 0))
                listen_sock.listen(5)
                bound_port = listen_sock.getsockname()[1]

                bound_dir = Path(tmp) / "bound"
                bound_dir.mkdir()
                fx_bound = AuditFixtureEnv(bound_dir, port=bound_port)
                make_executable(fx_bound.netstat_stub, "#!/usr/bin/env sh\nexit 0\n")
                res_fallback = fx_bound.run_audit("--offline", "--json")
                self.assertEqual(res_fallback.returncode, 0, res_fallback.stderr + res_fallback.stdout)
                chk_fb = next(c for c in json.loads(res_fallback.stdout)["checks"] if c["id"] == "listener")
                self.assertEqual(chk_fb["status"], "pass")
                self.assertTrue(chk_fb["details"].get("listening"))
                self.assertEqual(chk_fb["details"].get("method"), "tcp_connect_fallback")
                self.assertTrue(chk_fb["details"].get("netstatEmpty"))

            # 2. Simulated non-zero exit -> distinct command_failed reason with returncode
            make_executable(fx.netstat_stub, "#!/usr/bin/env sh\nexit 42\n")
            res_err = fx.run_audit("--offline", "--json")
            self.assertEqual(res_err.returncode, 1)
            chk_err = next(c for c in json.loads(res_err.stdout)["checks"] if c["id"] == "listener")
            self.assertEqual(chk_err["status"], "fail")
            self.assertEqual(chk_err["details"].get("reason"), "command_failed")
            self.assertEqual(chk_err["details"].get("returncode"), 42)

            # 3. Missing netstat binary -> distinct command_not_found reason
            res_missing = fx.run_audit(
                "--offline",
                "--json",
                extra_env={"AUDIT_NETSTAT_CMD": str(Path(tmp) / "nonexistent-netstat")},
            )
            self.assertEqual(res_missing.returncode, 1)
            chk_missing = next(c for c in json.loads(res_missing.stdout)["checks"] if c["id"] == "listener")
            self.assertEqual(chk_missing["status"], "fail")
            self.assertEqual(chk_missing["details"].get("reason"), "command_not_found")

            # 4. Outer-shell capture prevents Homebrew python3 subprocess empty-stdout false FAIL:
            # First call (outer shell) returns valid macOS listener; any second call (Python subprocess) returns empty.
            marker = Path(tmp) / "netstat-called"
            make_executable(
                fx.netstat_stub,
                "#!/usr/bin/env sh\n"
                f"if [ ! -f '{marker}' ]; then\n"
                f"  : > '{marker}'\n"
                f"  printf 'tcp4 0 0 127.0.0.1.{fx.port} *.* LISTEN\\n'\n"
                "fi\n"
                "exit 0\n",
            )
            res_shell = fx.run_audit("--offline", "--json")
            self.assertEqual(res_shell.returncode, 0, res_shell.stderr + res_shell.stdout)
            chk_shell = next(c for c in json.loads(res_shell.stdout)["checks"] if c["id"] == "listener")
            self.assertEqual(chk_shell["status"], "pass")
            self.assertTrue(chk_shell["details"].get("listening"))

    @unittest.skipUnless(sys.platform == "darwin", "macOS system netstat path")
    def test_system_netstat_precedes_shadowing_path_without_sbin(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            fx = AuditFixtureEnv(Path(tmp), port=sock.getsockname()[1])
            make_executable(fx.bin_dir / "netstat", "#!/bin/sh\nexit 42\n")
            res = fx.run_audit("--offline", "--json", extra_env={
                "AUDIT_NETSTAT_CMD": "",
                "PATH": f"{fx.bin_dir}:/opt/homebrew/bin:/usr/bin:/bin",
            })
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            listener = next(c for c in json.loads(res.stdout)["checks"] if c["id"] == "listener")
            # The system binary can still return empty stdout under a Homebrew
            # interpreter. Exit 42 from the shadow would fail before the fallback.
            self.assertIn(listener["details"]["method"], ("netstat", "tcp_connect_fallback"))

    def test_minimal_path_with_synthetic_system_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            for name in ("bash", "sh", "python3"):
                (fx.bin_dir / name).symlink_to(shutil.which(name))
            for name in ("netstat", "scutil", "pluginkit", "ps", "awk", "uname"):
                make_executable(fx.bin_dir / name, "#!/bin/sh\nexit 42\n")
            make_executable(fx.ps_stub, "#!/bin/sh\necho unrelated\n")
            make_executable(fx.pluginkit_stub, "#!/bin/sh\necho '- com.anthropic.aibo.macOS.widget(1)'\n")
            res = fx.run_audit("--offline", "--json", extra_env={"PATH": str(fx.bin_dir)})
            self.assertEqual((res.returncode, res.stderr), (0, ""))
            checks = {c["id"]: c for c in json.loads(res.stdout)["checks"]}
            self.assertEqual(checks["listener"]["details"]["method"], "netstat")
            self.assertEqual(checks["claude_duet_widget"]["status"], "pass")

    def test_default_proxy_ports_warn_without_repeating_dedicated_port(self):
        for port, dedicated_is_default in ((17896, False), (7891, True)):
            with self.subTest(port=port), tempfile.TemporaryDirectory() as tmp:
                fx = AuditFixtureEnv(Path(tmp), port=port)
                listed = (
                    f"tcp4 0 0 127.0.0.1.{port} *.* LISTEN",
                    "tcp6 0 0 ::1.7890 *.* LISTEN",
                    "tcp6 0 0 :::7892 :::* LISTEN",
                    "tcp 0 0 0.0.0.0:7893 0.0.0.0:* LISTEN",
                    "tcp4 0 0 *.7897 *.* LISTEN",
                    "tcp 0 0 127.0.0.1:1080 0.0.0.0:* LISTEN",
                    "tcp 0 0 127.0.0.1:10808 0.0.0.0:* LISTEN",
                    "tcp4 0 0 127.0.0.1.10809 *.* LISTEN",
                    "tcp4 0 0 127.0.0.1.78900 *.* LISTEN",
                    "tcp4 0 0 127.0.0.1.78901 *.* LISTEN",
                    "tcp4 0 0 127.0.0.1.8080 127.0.0.1.7891 ESTABLISHED",
                    "udp4 0 0 127.0.0.1.7891 *.*",
                )
                body = "\n".join(listed)
                make_executable(fx.netstat_stub, f"#!/bin/sh\ncat <<'EOF'\n{body}\nEOF\n")
                res = fx.run_audit("--offline", "--json")
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                report = json.loads(res.stdout)
                self.assertEqual(report["overall"], "pass")
                check = next(c for c in report["checks"] if c["id"] == "default_proxy_ports")
                self.assertEqual(check["status"], "warn")
                self.assertEqual(check["details"], {
                    "listeningPorts": [1080, 7890, 7892, 7893, 7897, 10808, 10809],
                    "dedicatedIsDefault": dedicated_is_default,
                })
                self.assertIn("17890", check["summary"])
                self.assertNotIn("0.0.0.0", res.stdout)
                if dedicated_is_default:
                    self.assertEqual(check["summary"].count(str(port)), 1)

    def test_default_proxy_ports_pass_or_skip_without_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            self.assertEqual(next(c for c in json.loads(fx.run_audit("--offline", "--json").stdout)["checks"]
                                  if c["id"] == "default_proxy_ports")["status"], "pass")
            make_executable(fx.netstat_stub, "#!/bin/sh\nexit 42\n")
            check = next(c for c in json.loads(fx.run_audit("--offline", "--json").stdout)["checks"]
                         if c["id"] == "default_proxy_ports")
            self.assertEqual((check["status"], check["details"]["reason"]), ("skip", "error"))

    def test_desktop_bundle_version_module_and_invalid_plist(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            contents = fx.apps_dir / "Claude.app" / "Contents"
            resources = contents / "Resources"
            resources.mkdir(parents=True)
            info = contents / "Info.plist"
            module = resources / "umber-finch.bin"
            binary = b"fixture-binary-payload"
            module.write_bytes(binary)
            for version, expected_status, expected_version, present in (
                ("20.3155.1", "warn", "20.3155.1", True),
                ("fixture-version-content", "warn", None, True),
                (None, "warn", None, True),
                ("19.39161.8", "pass", "19.39161.8", False),
            ):
                with self.subTest(version=version):
                    if version is None:
                        info.write_bytes(b"<?xml version='1.0'?><plist>fixture-malformed-plist")
                    else:
                        info.write_bytes(plistlib.dumps({"CFBundleShortVersionString": version, "Extra": "fixture-plist-content"},
                                                         fmt=plistlib.FMT_BINARY))
                    if not present:
                        module.unlink()
                    res = fx.run_audit("--offline", "--json")
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    check = next(c for c in json.loads(res.stdout)["checks"] if c["id"] == "claude_desktop_bundle")
                    self.assertEqual(check["status"], expected_status)
                    details = {"version": expected_version, "umberFinchPresent": present}
                    if version is None:
                        details["versionIssue"] = "invalid_plist"
                    if present:
                        details["umberFinchLocation"] = "Contents/Resources/umber-finch.bin"
                    self.assertEqual(check["details"], details)
                    if present:
                        self.assertIn("20.3155.2+", check["summary"])
                        self.assertEqual(module.read_bytes(), binary)
                    self.assertNotIn("fixture-", res.stdout + res.stderr)

    def test_well_formed_plist_with_invalid_date_preserves_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            contents = fx.apps_dir / "Claude.app" / "Contents"
            resources = contents / "Resources"
            resources.mkdir(parents=True)
            (contents / "Info.plist").write_bytes(
                b'<?xml version="1.0" encoding="UTF-8"?>\n'
                b'<plist version="1.0"><dict><key>CFBundleShortVersionString</key><string>20.3155.1</string>'
                b'<key>FixtureDate</key><date>invalid</date></dict></plist>'
            )
            (resources / "umber-finch.bin").touch()
            for flags in (("--offline",), ("--offline", "--json")):
                with self.subTest(flags=flags):
                    res = fx.run_audit(*flags)
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    self.assertEqual(res.stderr, "")
                    self.assertNotIn("FixtureDate", res.stdout)
                    if "--json" in flags:
                        report = json.loads(res.stdout)
                        self.assertEqual(report["overall"], "pass")
                        check = next(c for c in report["checks"] if c["id"] == "claude_desktop_bundle")
                        self.assertEqual(check["status"], "warn")
                        self.assertEqual(check["details"], {
                            "version": None, "umberFinchPresent": True, "versionIssue": "invalid_plist",
                            "umberFinchLocation": "Contents/Resources/umber-finch.bin",
                        })
                    else:
                        self.assertIn("[WARN", res.stdout)
                        self.assertIn("Claude.app (version unavailable) includes umber-finch.bin", res.stdout)
                        self.assertIn("Info.plist could not be parsed", res.stdout)
                        self.assertIn("Overall: PASS", res.stdout)

    def desktop_asar_fixture(self, tmp):
        fx = AuditFixtureEnv(Path(tmp))
        resources = fx.apps_dir / "Claude.app" / "Contents" / "Resources"
        resources.mkdir(parents=True)
        (resources.parent / "Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": "20.3155.1"}))
        return fx, resources / "app.asar"

    def desktop_check_json(self, fx):
        result = fx.run_audit("--offline", "--json")
        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual((report["schemaVersion"], report["overall"]), (1, "pass"))
        return result.stdout, next(c for c in report["checks"] if c["id"] == "claude_desktop_bundle")

    def test_desktop_asar_embedded_module_warns_without_changing_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            module = {"size": 21, "offset": "0"}
            toc = {"files": {"resources": {"files": {"umber-finch.bin": module, "fixture-private-entry": module}}}}
            data = make_asar(json.dumps(toc).encode()) + b"fixture-private-bytes"
            asar.write_bytes(data)
            mtime = asar.stat().st_mtime_ns
            location = "Contents/Resources/app.asar!/resources/umber-finch.bin"

            result = fx.run_audit("--offline")
            self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
            self.assertRegex(result.stdout, r"\[WARN\s*\] claude_desktop_bundle:")
            self.assertIn(location, result.stdout)
            output, check = self.desktop_check_json(fx)
            self.assertEqual(check["status"], "warn")
            self.assertIn(location, check["summary"])
            self.assertEqual(check["details"], {
                "version": "20.3155.1", "umberFinchPresent": True, "umberFinchLocation": location,
            })
            self.assertNotIn("fixture-private-", result.stdout + output)
            self.assertNotIn(str(asar), result.stdout + output)
            self.assertEqual(asar.read_bytes(), data)
            self.assertEqual(asar.stat().st_mtime_ns, mtime)

    def test_desktop_asar_through_symlink_passes_with_clean_toc(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            target = asar.with_name("archive")
            target.write_bytes(make_asar(b'{"files":{"resources":{"files":{"benign.js":{"size":0,"offset":"0"}}}}}'))
            asar.symlink_to(target.name)

            _, check = self.desktop_check_json(fx)
            self.assertEqual(check["status"], "pass")
            self.assertEqual(check["details"], {"version": "20.3155.1", "umberFinchPresent": False})

    def test_desktop_asar_finds_nested_entry_without_exposing_parent_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            toc = b'{"files":{"resources":[],"unknown":{},"fixture-private-dir":' + b'{"files":{"next":' * 200
            toc += b'{"files":{"umber-finch.bin":{"size":0,"offset":"0"}}}' + b'}}' * 201
            asar.write_bytes(make_asar(toc))

            output, check = self.desktop_check_json(fx)
            self.assertEqual(check["status"], "warn")
            self.assertTrue(check["details"]["umberFinchPresent"])
            self.assertEqual(check["details"]["umberFinchLocation"],
                             "Contents/Resources/app.asar (umber-finch.bin outside resources/)")
            self.assertNotIn("fixture-private-dir", output)

    def test_desktop_unpacked_module_warns_even_with_invalid_asar(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            asar.write_bytes(b"invalid archive")
            unpacked = asar.parent / "app.asar.unpacked" / "resources" / "umber-finch.bin"
            unpacked.parent.mkdir(parents=True)
            unpacked.write_bytes(b"fixture-private-module")

            _, check = self.desktop_check_json(fx)
            self.assertEqual(check["status"], "warn")
            self.assertTrue(check["details"]["umberFinchPresent"])
            self.assertEqual(check["details"]["umberFinchLocation"],
                             "Contents/Resources/app.asar.unpacked/resources/umber-finch.bin")

    def test_desktop_asar_bad_toc_warns(self):
        toc = b'{"files":{}}'
        # A valid 13-byte JSON string needs three bytes of Pickle padding.
        padded = make_asar(toc + b" ")
        _, pickle_size, payload_size, str_len = struct.unpack("<IIII", padded[:16])
        body = padded[16:]
        cases = {
            "short_header": bytes(15),
            "bad_header_size": struct.pack("<IIII", 8, pickle_size, payload_size, str_len) + body,
            "empty_toc": struct.pack("<IIII", 4, 8, 4, 0),
            "oversized_toc": make_asar(b" " * (16 * 1024 * 1024) + toc),
            "truncated_toc": make_asar(toc)[:-1],
            "short_payload_size": struct.pack("<IIII", 4, pickle_size - 1, payload_size - 1, str_len) + body,
            "short_pickle_size": struct.pack("<IIII", 4, pickle_size - 1, payload_size, str_len) + body,
            "malformed-header": struct.pack("<IIII", 4, 21, 16, len(toc)) + toc + b"\0",
            "pickle-past-eof": struct.pack("<IIII", 4, 24, 20, len(toc)) + toc,
            "missing-pickle-padding": padded[:-1],
            "invalid_utf8": make_asar(b"\xff"),
            "invalid_json": make_asar(b'{"files":'),
            "non_json_constant": make_asar(b'{"files":{},"extra":NaN}'),
            "duplicate-key": make_asar(b'{"files":{"fixture-private":null},"files":{}}'),
            "array_root": make_asar(b"[]"),
            "null_files": make_asar(b'{"files":null}'),
        }
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            asar.write_bytes(make_asar(toc))
            _, check = self.desktop_check_json(fx)
            self.assertEqual(check["status"], "pass")
            for name, data in cases.items():
                with self.subTest(case=name):
                    asar.write_bytes(data)
                    output, check = self.desktop_check_json(fx)
                    self.assertEqual(check["status"], "warn")
                    self.assertEqual(check["details"]["asarIssue"], "asar_unverified")
                    self.assertFalse(check["details"]["umberFinchPresent"])
                    self.assertNotIn(str(asar), output)

    def test_desktop_asar_validates_directory_structure(self):
        cases = (
            ("empty-root", b'{"files":{}}', "pass"),
            ("empty-resources", b'{"files":{"resources":{"files":{}}}}', "pass"),
            ("valid-files-and-link", b'{"files":{"packed":{"size":0,"offset":"0"},'
             b'"unpacked":{"unpacked":true},"link":{"link":"packed"}}}', "pass"),
            ("malformed-directory", b'{"files":{"resources":{}}}', "warn"),
            ("malformed-resources", b'{"files":{"resources":{"files":[]}}}', "warn"),
            ("malformed-nested-directory", b'{"files":{"sub":{"files":{"inner":{"files":"bad"}}}}}', "warn"),
            ("non-dictionary-entry", b'{"files":{"a":null}}', "warn"),
            ("empty-link", b'{"files":{"a":{"link":""}}}', "warn"),
            ("invalid-file-size", b'{"files":{"a":{"size":-1,"offset":"0"}}}', "warn"),
            ("boolean-file-size", b'{"files":{"a":{"size":true,"offset":"0"}}}', "warn"),
            ("missing-file-offset", b'{"files":{"a":{"size":0}}}', "warn"),
            ("null-offset", b'{"files":{"a":{"size":0,"offset":null}}}', "warn"),
            ("negative-offset", b'{"files":{"a":{"size":0,"offset":"-1"}}}', "warn"),
            ("invalid-module-offset", b'{"files":{"umber-finch.bin":{"size":0,"offset":false}}}', "warn"),
            ("invalid-unpacked-size", b'{"files":{"umber-finch.bin":{"unpacked":true,"size":false}}}', "warn"),
            ("module-is-folder", b'{"files":{"umber-finch.bin":{"files":{}}}}', "warn"),
            ("malformed-module-directory", b'{"files":{"resources":{"files":{"umber-finch.bin":{"files":[]}}}}}', "warn"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            for name, toc, status in cases:
                with self.subTest(case=name):
                    asar.write_bytes(make_asar(toc))
                    _, check = self.desktop_check_json(fx)
                    self.assertEqual(check["status"], status)
                    self.assertFalse(check["details"]["umberFinchPresent"])
                    self.assertEqual(check["details"].get("asarIssue"), "asar_unverified" if status == "warn" else None)

    @unittest.skipIf(os.geteuid() == 0, "root can traverse directories with mode 000")
    def test_desktop_asar_resources_permission_denied_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            asar.write_bytes(make_asar(b'{"files":{"umber-finch.bin":{"size":0,"offset":"0"}}}'))
            resources = asar.parent
            mode = stat.S_IMODE(resources.stat().st_mode)
            try:
                resources.chmod(0)
                with self.assertRaises(PermissionError):
                    asar.lstat()
                _, check = self.desktop_check_json(fx)
                self.assertEqual(check["status"], "warn")
                self.assertEqual(check["details"]["asarIssue"], "asar_unverified")
                self.assertFalse(check["details"]["umberFinchPresent"])
            finally:
                resources.chmod(mode)

    def test_desktop_asar_distinguishes_absent_and_non_directory_resources(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            resources = asar.parent
            resources.rmdir()
            _, check = self.desktop_check_json(fx)
            self.assertEqual(check["status"], "pass")
            self.assertNotIn("asarIssue", check["details"])

            resources.touch()
            _, check = self.desktop_check_json(fx)
            self.assertEqual(check["status"], "warn")
            self.assertEqual(check["details"]["asarIssue"], "asar_unverified")

    def test_desktop_asar_reads_only_header_and_toc(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            toc = b'{"files":{}} '
            asar.write_bytes(make_asar(toc) + b"fixture-archive-body")
            trace = Path(tmp) / "asar-reads.json"
            (Path(tmp) / "sitecustomize.py").write_text(textwrap.dedent("""\
                import atexit
                import io
                import json
                import os
                from pathlib import Path

                target = os.stat(os.environ["AUDIT_TEST_ASAR"])
                trace = Path(os.environ["AUDIT_TEST_ASAR_TRACE"])
                reads = []
                fdopen = os.fdopen
                raw_read = os.read
                raw_pread = os.pread

                def is_target(fd):
                    opened = os.fstat(fd)
                    return (opened.st_dev, opened.st_ino) == (target.st_dev, target.st_ino)

                def traced_read(fd, size):
                    if not is_target(fd):
                        return raw_read(fd, size)
                    offset = os.lseek(fd, 0, os.SEEK_CUR)
                    data = raw_read(fd, size)
                    reads.append((offset, size, len(data)))
                    return data

                def traced_pread(fd, size, offset):
                    data = raw_pread(fd, size, offset)
                    if is_target(fd):
                        reads.append((offset, size, len(data)))
                    return data

                class TracedFile:
                    def __init__(self, file):
                        if not isinstance(file, io.FileIO):
                            raise AssertionError("archive reads must be unbuffered")
                        self.file = file
                        self.fileno = file.fileno
                        self.seek = file.seek

                    def __enter__(self):
                        self.file.__enter__()
                        return self

                    def __exit__(self, *args):
                        return self.file.__exit__(*args)

                    def read(self, size=-1):
                        offset = self.file.tell()
                        data = self.file.read(size)
                        reads.append((offset, size, len(data)))
                        return data

                    def readinto(self, buffer):
                        offset = self.file.tell()
                        count = self.file.readinto(buffer)
                        reads.append((offset, len(buffer), count))
                        return count

                def traced_fdopen(fd, *args, **kwargs):
                    file = fdopen(fd, *args, **kwargs)
                    if is_target(fd):
                        return TracedFile(file)
                    return file

                os.fdopen = traced_fdopen
                os.read = traced_read
                os.pread = traced_pread
                atexit.register(lambda: trace.write_text(json.dumps(reads), encoding="utf-8"))
                """), encoding="utf-8")
            result = fx.run_audit("--offline", "--json", extra_env={
                "PYTHONPATH": tmp,
                "PYTHONNOUSERSITE": "1",
                "AUDIT_TEST_ASAR": str(asar),
                "AUDIT_TEST_ASAR_TRACE": str(trace),
            })
            self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
            check = next(c for c in json.loads(result.stdout)["checks"] if c["id"] == "claude_desktop_bundle")
            self.assertEqual(check["status"], "pass")
            reads = json.loads(trace.read_text(encoding="utf-8"))
            end = 16 + len(toc)
            offset = 0
            for start, requested, count in reads:
                self.assertGreater(requested, 0, reads)
                self.assertLessEqual(start + requested, end, reads)
                self.assertEqual(start, offset, reads)
                self.assertGreater(count, 0, reads)
                offset += count
            self.assertEqual(offset, end, reads)

    def test_desktop_asar_nonregular_files_warn_without_blocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            for name, create in (
                ("fifo", os.mkfifo), ("directory", Path.mkdir),
                ("device_symlink", lambda path: path.symlink_to(os.devnull)),
                ("dangling_symlink", lambda path: path.symlink_to("missing")),
            ):
                with self.subTest(case=name):
                    create(asar)
                    result = fx.run_audit("--offline")
                    self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
                    self.assertRegex(result.stdout, r"\[WARN\s*\] claude_desktop_bundle:")
                    self.assertIn("app.asar directory index could not be verified", result.stdout)
                    self.assertNotIn(str(asar), result.stdout)
                    if name == "directory":
                        asar.rmdir()
                    else:
                        asar.unlink()

    def test_extracted_module_folder_is_inconclusive(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx, asar = self.desktop_asar_fixture(tmp)
            (asar.parent / "umber-finch.bin").mkdir()
            _, check = self.desktop_check_json(fx)
            self.assertEqual(check["status"], "warn")
            self.assertFalse(check["details"]["umberFinchPresent"])
            self.assertEqual(check["details"]["asarIssue"], "asar_unverified")
            asar.write_bytes(make_asar(b'{"files":{"umber-finch.bin":{"size":0,"offset":"0"}}}'))
            _, check = self.desktop_check_json(fx)
            self.assertTrue(check["details"]["umberFinchPresent"])
            self.assertIn("app.asar", check["details"]["umberFinchLocation"])
            self.assertNotIn("asarIssue", check["details"])

    def test_sentry_cache_counts_only_and_stays_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            queue = fx.sentry_dir / "queue" / "queue-v2.json"
            queue.parent.mkdir(parents=True)
            scope = fx.sentry_dir / "scope_v3.json"
            org = fx.sentry_dir / "dump-organizations.json"
            scope_content = {
                "scope": {
                    "breadcrumbs": [{"message": "fixture-breadcrumb"}] * 100,
                    "user": {"email": "fixture-email@example.invalid", "id": "fixture-id"},
                    "fingerprint": ["fixture-fingerprint"],
                }
            }

            def inspect(expected_status, queued, crumbs, present):
                for args in (("--json",), ()):
                    res = fx.run_audit("--offline", *args)
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    self.assertNotIn("fixture-", res.stdout + res.stderr)
                    if not args and expected_status == "warn" and crumbs is not None:
                        self.assertIn(f"scope breadcrumbs: {crumbs}", res.stdout)
                    if args:
                        check = next(c for c in json.loads(res.stdout)["checks"] if c["id"] == "claude_sentry_cache")
                        self.assertEqual(check["status"], expected_status)
                        self.assertEqual((check["details"]["queueEntries"], check["details"]["breadcrumbs"],
                                          check["details"]["organizationsPresent"]), (queued, crumbs, present))

            for empty in ("", "  \n[  ]\n"):
                queue.write_text(empty, encoding="utf-8")
                inspect("pass", 0, None, False)
            scope.write_text(json.dumps(scope_content), encoding="utf-8")
            inspect("warn", 0, 100, False)
            queue.write_text(json.dumps([{"body": "fixture-queued-body"}]), encoding="utf-8")
            org.write_text("fixture-org-name", encoding="utf-8")
            before = {file: (file.read_bytes(), file.stat().st_mtime_ns) for file in (queue, scope, org)}
            inspect("warn", 1, 100, True)
            self.assertEqual({file: (file.read_bytes(), file.stat().st_mtime_ns) for file in before}, before)
            scope.unlink()
            org.unlink()
            inspect("warn", 1, None, False)
            queue.write_text("fixture-malformed-payload", encoding="utf-8")
            inspect("warn", None, None, False)
            queue.unlink()
            org.write_text("fixture-org-name", encoding="utf-8")
            inspect("warn", None, None, True)
            org.unlink()
            inspect("pass", None, None, False)

    def privacy_check(self, fx, name):
        res = fx.run_audit("--offline", "--json")
        self.assertEqual((res.returncode, res.stderr), (0, ""))
        self.assertNotIn("fixture-private", res.stdout)
        self.assertNotIn(str(fx.root), res.stdout)
        report = json.loads(res.stdout)
        self.assertEqual((report["schemaVersion"], report["overall"]), (1, "pass"))
        return next(c for c in report["checks"] if c["id"] == name)

    def test_sentry_scope_invalid_counts_and_linked_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            check = self.privacy_check(fx, "claude_sentry_cache")
            self.assertEqual((check["status"], check["details"]["reason"]), ("skip", "cache_not_found"))
            fx.sentry_dir.mkdir()
            scope = fx.sentry_dir / "scope_v3.json"
            for content in (b'[]', b'{"breadcrumbs":[NaN]}', b'{"breadcrumbs":[1],"breadcrumbs":[]}',
                            b'{"breadcrumbs":"fixture-private"}', b'\xff', b'{"fixture-private":'):
                with self.subTest(content=content):
                    scope.write_bytes(content)
                    check = self.privacy_check(fx, "claude_sentry_cache")
                    self.assertEqual(check["status"], "warn")
                    self.assertTrue(check["details"]["scopePresent"])
                    self.assertIsNone(check["details"]["breadcrumbs"])
                    self.assertEqual(scope.read_bytes(), content)
            scope.write_bytes(b'{"breadcrumbs":[{"message":"fixture-private"}]}')
            other = fx.root / "fixture-private"
            other.mkdir()
            (other / "queue-v2.json").write_text('[{"body":"fixture-private"}]')
            (fx.sentry_dir / "queue").symlink_to(other)
            check = self.privacy_check(fx, "claude_sentry_cache")
            self.assertEqual(check["details"]["breadcrumbs"], 1)
            self.assertEqual(check["details"]["queueState"], "unavailable")
            self.assertIsNone(check["details"]["queueEntries"])

    def test_sentry_linked_cache_and_oversized_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            other = fx.root / "fixture-private"
            other.mkdir()
            (other / "scope_v3.json").write_bytes(b'{"breadcrumbs":[{}]}')
            fx.sentry_dir.symlink_to(other)
            for suffix in ("", "/"):
                with self.subTest(suffix=suffix):
                    res = fx.run_audit("--offline", "--json", extra_env={"AUDIT_SENTRY_DIR": str(fx.sentry_dir) + suffix})
                    self.assertEqual((res.returncode, res.stderr), (0, ""))
                    check = next(c for c in json.loads(res.stdout)["checks"] if c["id"] == "claude_sentry_cache")
                    self.assertEqual((check["status"], check["details"]), ("skip", {"reason": "cache_unavailable"}))
            fx.sentry_dir.unlink()
            fx.sentry_dir.mkdir()
            scope = fx.sentry_dir / "scope_v3.json"
            scope.symlink_to(other / scope.name)
            self.assertIsNone(self.privacy_check(fx, "claude_sentry_cache")["details"]["breadcrumbs"])
            scope.unlink()
            limit = 4 * 1024 * 1024
            scope.write_bytes(b'{"breadcrumbs":[]}'.ljust(limit))
            self.assertEqual(self.privacy_check(fx, "claude_sentry_cache")["details"]["breadcrumbs"], 0)
            with scope.open("ab") as stream:
                stream.write(b" ")
            self.assertIsNone(self.privacy_check(fx, "claude_sentry_cache")["details"]["breadcrumbs"])

    @unittest.skipIf(os.geteuid() == 0, "root can traverse directories with mode 000")
    def test_sentry_cache_permission_denied_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            fx.sentry_dir.mkdir()
            scope = fx.sentry_dir / "scope_v3.json"
            scope.write_text('{"breadcrumbs":[]}')
            for item in (scope, fx.sentry_dir):
                mode = stat.S_IMODE(item.stat().st_mode)
                try:
                    item.chmod(0)
                    with self.assertRaises(PermissionError):
                        scope.read_bytes()
                    check = self.privacy_check(fx, "claude_sentry_cache")
                    if item == scope:
                        self.assertEqual(check["status"], "warn")
                        self.assertTrue(check["details"]["scopePresent"])
                        self.assertIsNone(check["details"]["breadcrumbs"])
                    else:
                        self.assertEqual(check["status"], "skip")
                        self.assertEqual(check["details"], {"reason": "cache_unavailable"})
                finally:
                    item.chmod(mode)
                self.assertEqual(self.privacy_check(fx, "claude_sentry_cache")["details"]["breadcrumbs"], 0)

    def test_duet_widget_unknown_is_not_inactive(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            ident = "com.anthropic.aibo.macOS.widget"
            for query, ps, status, enabled, running, registered in (
                ("exit 1", "echo unrelated", "skip", None, False, None),
                ("echo fixture-private", "echo unrelated", "skip", None, False, None),
                (f"echo '? {ident}'", "echo unrelated", "skip", None, False, True),
                (f"echo '= {ident}'", "echo unrelated", "skip", None, False, True),
                (f"echo '- {ident}'", r"printf '\377'", "skip", False, None, True),
                (f"echo '- {ident}'; echo fixture-private", "echo unrelated", "skip", None, False, True),
                (f"echo '+ {ident}'; echo fixture-private", "echo unrelated", "warn", True, False, True),
                (f"echo '- {ident}'", "exit 0", "skip", False, None, True),
                (f"echo '- {ident}'", "exit 42", "skip", False, None, True),
                ("exit 1", "echo /fixture-private/AiboDirectWidgetExtension", "warn", None, True, None),
                (f"echo '+ {ident}'", "exit 42", "warn", True, None, True),
                (f"echo '- {ident}'", "echo unrelated", "pass", False, False, True),
            ):
                with self.subTest(query=query, ps=ps):
                    make_executable(fx.pluginkit_stub, f"#!/bin/sh\n{query}\n")
                    make_executable(fx.ps_stub, f"#!/bin/sh\n{ps}\n")
                    check = self.privacy_check(fx, "claude_duet_widget")
                    self.assertEqual(check["status"], status)
                    self.assertEqual(check["details"], {"enabled": enabled, "running": running, "registered": registered})
                    if status == "skip":
                        self.assertIn("could not be fully verified", check["summary"])

    def test_duet_widget_election_and_process_use_read_only_queries(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            (fx.apps_dir / "Claude Duet.app").mkdir()
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, include_duet=True))
            ident = "com.anthropic.aibo.macOS.widget"
            for tag, process, expected in (
                ("+", "unrelated", "warn"),
                ("", "unrelated", "warn"),
                ("-", "/fixture-private/AiboDirectWidgetExtension", "warn"),
                ("-", "/fixture-private/AiboDirectWidgetExtension-helper", "pass"),
                ("?", "unrelated", "skip"),
            ):
                with self.subTest(tag=tag, process=process):
                    make_executable(
                        fx.pluginkit_stub, f"#!/bin/sh\n[ \"$*\" = '-m -i {ident}' ] || exit 42\n"
                        f"printf '%s\\n' '{tag}    {ident}(1)'\n",
                    )
                    make_executable(fx.ps_stub, f"#!/bin/sh\n[ \"$*\" = '-axo comm=' ] || exit 42\n"
                                    f"printf '%s\\n' '{process}'\n")
                    res = fx.run_audit("--offline", "--json")
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    check = next(c for c in json.loads(res.stdout)["checks"] if c["id"] == "claude_duet_widget")
                    self.assertEqual(check["status"], expected)
                    self.assertNotIn("fixture-private", res.stdout + res.stderr)
                    if expected == "warn":
                        self.assertIn(f"pluginkit -e ignore -i {ident}", check["summary"])
                        self.assertIn(f"pluginkit -e default -i {ident}", check["summary"])
                        self.assertIn("use election explicitly enables", check["summary"])
                        self.assertIn("codesign --verify --strict", check["summary"])

    def test_lulu_native_devid_conflicts_global_allowlist_and_static_json_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # 1. XML NSKeyedArchiver with authentic Developer ID keys -> PASS
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port), fmt=plistlib.FMT_XML)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 0)

            # 2. Static reference JSON passed to --lulu-rules or --lulu-plist -> MUST FAIL (B6)
            ref_json = TEMPLATES_DIR / "lulu-rules.template.json"
            self.assertEqual(fx.run_audit("--offline", "--json", lulu_rules_override=ref_json).returncode, 1)
            self.assertEqual(fx.run_audit("--offline", "--json", lulu_plist_override=ref_json).returncode, 1)

            # 3. Bare unverified signing IDs (without Q6L2SF6YDW authority) -> MUST FAIL (B6)
            bare_specs = [
                {"key": ident, "endpointAddr": "127.0.0.1", "endpointPort": str(fx.port), "action": "allow"}
                for ident in ALLOW_PROXY_IDENTITIES
            ]
            fx.write_lulu_rules(bare_specs)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # 4. Decoy string-only XML and binary plists -> MUST FAIL
            decoy = {"notes": [dev_id_key(i) for i in ALLOW_PROXY_IDENTITIES + BLOCK_ALL_IDENTITIES]}
            for fmt in (plistlib.FMT_XML, plistlib.FMT_BINARY):
                with open(fx.lulu_rules_path, "wb") as fh:
                    plistlib.dump(decoy, fh, fmt=fmt)
                self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # Restore valid native rules
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port))

            # 5. B8 vector 1: Extra external endpoint Allow on protected identity -> MUST FAIL
            extra_external_allow = default_valid_lulu_rule_specs(fx.root, fx.port) + [{
                "key": dev_id_key("com.anthropic.claude-code"),
                "signatureIdentifier": "com.anthropic.claude-code",
                "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                "endpointAddr": "api.example.com",
                "endpointPort": "443",
                "action": "allow",
            }]
            fx.write_lulu_rules(extra_external_allow)
            res_ext = fx.run_audit("--offline", "--json")
            self.assertEqual(res_ext.returncode, 1)
            self.assertIn("conflicting allow rule outside", res_ext.stdout)

            # 6. B8 vector 2: Native global bucket "*" (NO synthetic isGlobal key!) -> MUST FAIL
            global_allow = default_valid_lulu_rule_specs(fx.root, fx.port) + [{
                "groupKey": "*",
                "key": "*",
                "path": "*",
                "endpointAddr": "api.example.com",
                "endpointPort": "443",
                "action": "allow",
            }]
            fx.write_lulu_rules(global_allow)
            res_glob = fx.run_audit("--offline", "--json")
            self.assertEqual(res_glob.returncode, 1)
            self.assertIn("conflicting active global allow", res_glob.stdout)

            # 6b. B8 vector 2b: Subdirectory Allow inside /Applications/Claude.app/Contents/Frameworks/* -> MUST FAIL
            subdir_allow = default_valid_lulu_rule_specs(fx.root, fx.port) + [{
                "groupKey": "/Applications/Claude.app/Contents/Frameworks/*",
                "key": "/Applications/Claude.app/Contents/Frameworks/*",
                "path": "/Applications/Claude.app/Contents/Frameworks/*",
                "endpointAddr": "api.example.com",
                "endpointPort": "443",
                "action": "allow",
            }]
            fx.write_lulu_rules(subdir_allow)
            res_sub = fx.run_audit("--offline", "--json")
            self.assertEqual(res_sub.returncode, 1)
            self.assertIn("conflicting directory allow", res_sub.stdout)

            # 6c. B6: Claude Code rules placed under an unrelated outer bucket -> MUST FAIL
            misplaced_bucket = [
                {**s, "groupKey": "com.example.unrelated:Developer ID Application: Example"}
                if s["key"] == dev_id_key("com.anthropic.claude-code")
                else s
                for s in default_valid_lulu_rule_specs(fx.root, fx.port)
            ]
            fx.write_lulu_rules(misplaced_bucket)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # 6d. B6: Directory fallback missing trailing /* -> MUST FAIL
            no_wildcard_dir = [
                {**s, "groupKey": "/Applications/Claude.app", "key": "/Applications/Claude.app", "path": "/Applications/Claude.app"}
                if s["key"] == "/Applications/Claude.app/*"
                else s
                for s in default_valid_lulu_rule_specs(fx.root, fx.port)
            ]
            fx.write_lulu_rules(no_wildcard_dir)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # Restore valid rules
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port))

            # 7. B8 vector 3: useAllowList=True in LuLu preferences -> MUST FAIL
            fx.write_lulu_plist(use_allow_list=True, allow_list_path=str(fx.lulu_dir / "allowlist.txt"))
            res_al = fx.run_audit("--offline", "--json")
            self.assertEqual(res_al.returncode, 1)
            self.assertIn("global_allowlist_enabled", res_al.stdout)

            # 8. Disabled LuLu (bool True AND Objective-C non-zero int 2) / allowLocalHost=True / unset -> FAIL
            fx.write_lulu_plist(disabled=True)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)
            fx.write_lulu_plist(disabled=2)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)
            fx.write_lulu_plist(allow_localhost=True)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)
            fx.write_lulu_plist(include_allow_localhost=False)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # 8b. B6: Active profile preferences.plist omits passiveMode while root has passiveMode=True -> MUST FAIL
            fx.write_lulu_plist(current_profile="minimal")
            prof_minimal_dir = fx.lulu_dir / "minimal"
            prof_minimal_dir.mkdir(parents=True, exist_ok=True)
            with open(prof_minimal_dir / "preferences.plist", "wb") as fh:
                plistlib.dump({"useAllowList": False}, fh, fmt=plistlib.FMT_XML)
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port), path=prof_minimal_dir / "rules.plist")
            self.assertEqual(fx.run_audit("--offline", "--json", pass_lulu_rules=False).returncode, 1)

            # Restore clean default prefs
            fx.write_lulu_plist()

            # 9. Directory fallback with 127.0.0.1:17896 allow -> MUST FAIL
            bad_dir_specs = default_valid_lulu_rule_specs(fx.root, fx.port) + [
                {"key": "/Applications/Claude.app/*", "endpointAddr": "127.0.0.1", "endpointPort": str(fx.port), "action": "allow", "isDirectory": True}
            ]
            fx.write_lulu_rules(bad_dir_specs)
            self.assertEqual(fx.run_audit("--offline", "--json").returncode, 1)

            # 10. Missing / unreadable rules file -> overall == "unverified" (exit 3)
            fx.lulu_rules_path.unlink()
            res_missing = fx.run_audit("--offline", "--json")
            self.assertEqual(res_missing.returncode, 3, res_missing.stdout)
            self.assertEqual(json.loads(res_missing.stdout)["overall"], "unverified")

            if hasattr(os, "geteuid") and os.geteuid() != 0:
                fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port))
                fx.lulu_rules_path.chmod(0)
                try:
                    res_unreadable = fx.run_audit("--offline", "--json")
                    self.assertEqual(res_unreadable.returncode, 3, res_unreadable.stdout)
                    self.assertEqual(json.loads(res_unreadable.stdout)["overall"], "unverified")
                finally:
                    fx.lulu_rules_path.chmod(0o600)

    def test_invalid_cli_arguments_exit_2(self):
        for bad_args in (
            ["--port", "abc"],
            ["--port", "08"],
            ["--port", "0017896"],
            ["--port", "0"],
            ["--port", "99999"],
            ["--port", "999999999999999999999"],
            ["--pac-port", "0"],
            ["--pac-port", "08"],
            ["--pac-port", "99999"],
            ["--unknown-flag"],
            ["--port"],
            ["--pac-port"],
            ["--pac-file"],
            ["--claude-log"],
            ["--claude-versions-dir"],
            ["--hosts-file"],
        ):
            res = subprocess.run([str(AUDIT_SCRIPT), *bad_args], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 2, f"Expected exit 2 for {bad_args}, got {res.returncode}: {res.stderr}")
        res_hosts_missing = subprocess.run(
            [str(AUDIT_SCRIPT), "--hosts-file"], capture_output=True, text=True, check=False
        )
        self.assertEqual(res_hosts_missing.returncode, 2)
        self.assertIn("--hosts-file requires a value", res_hosts_missing.stderr)

    def test_templates_clash_party_deepmerge_js_validation_and_lulu_spec(self):
        # 1. YAML template: +key prepend deepMerge, empty-fallback: REJECT, multiline no-DIRECT
        yaml_text = (TEMPLATES_DIR / "clash-party-override.yaml").read_text(encoding="utf-8")
        self.assertIn("+listeners:", yaml_text)
        self.assertIn("+proxy-groups:", yaml_text)
        self.assertIn("+rules:", yaml_text)
        self.assertIn("empty-fallback: REJECT", yaml_text)
        self.assertNotIn("prepend-rules:", yaml_text)
        self.assertIsNone(
            re.search(r"^\s*-\s*DIRECT\s*$", yaml_text, re.MULTILINE),
            "Fail-closed YAML template must never include DIRECT",
        )

        sections = {}
        current_key = None
        for raw_line in yaml_text.splitlines():
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if not raw_line.startswith(" ") and stripped.endswith(":"):
                current_key = stripped[:-1]
                sections[current_key] = []
            elif current_key == "+rules" and stripped.startswith("- "):
                sections[current_key].append(stripped[2:].strip())

        merged_rules = sections["+rules"] + ["MATCH,DefaultProxy"]
        yaml_group_rules = [r for r in sections["+rules"] if r.endswith(",<YOUR_CLAUDE_FAIL_CLOSED_GROUP>")]
        yaml_udp_rules = [r for r in sections["+rules"] if r.startswith("AND,((NETWORK,UDP),(") and r.endswith(")),REJECT")]
        expected_matchers = [
            "PROCESS-NAME,Claude",
            "PROCESS-NAME,Claude Helper",
            "PROCESS-NAME,Aibo",
            "PROCESS-NAME,claude",
            "PROCESS-NAME,claude.exe",
            "PROCESS-PATH-REGEX,.*/Claude/claude-code/.*",
        ] + [f"DOMAIN-SUFFIX,{host}" for host in self.pac_domains()]
        self.assertEqual(merged_rules[-1], "MATCH,DefaultProxy")
        first_group_idx = sections["+rules"].index(yaml_group_rules[0])
        self.assertEqual(len(yaml_group_rules), len(expected_matchers))
        self.assertEqual(len(yaml_udp_rules), len(expected_matchers))
        for matcher in expected_matchers:
            udp_rule = f"AND,((NETWORK,UDP),({matcher})),REJECT"
            self.assertLess(sections["+rules"].index(udp_rule), first_group_idx)

        # 2. JS Override: placeholders, empty proxies without providers, with providers, unknown node, lockdown, idempotency
        js_path = TEMPLATES_DIR / "clash-party-override.js"
        syntax = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True, check=False)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        node_script = f"""
const assert = require('assert');
const {{ main, CLAUDE_PORT }} = require({json.dumps(str(js_path))});

const sample = {{
  proxies: [{{ name: 'NodeA' }}, {{ name: 'NodeB' }}],
  listeners: [{{ name: 'other', type: 'mixed', port: 7890 }}],
  'proxy-groups': [{{ name: 'Proxy', type: 'select', proxies: ['NodeA'] }}],
  rules: ['MATCH,Proxy'],
}};

// Unreplaced placeholders MUST throw
assert.throws(() => main(sample), /unreplaced placeholder/i);

// Missing or empty static config.proxies MUST throw even when proxy-providers is present (P2-1-Nit)
assert.throws(
  () => main({{ rules: [] }}, {{ group: 'Claude-Shield', proxies: ['NodeA', 'NodeB'] }}),
  /static config\\.proxies is missing or empty/i
);
assert.throws(
  () => main({{ proxies: [], rules: [] }}, {{ group: 'Claude-Shield', proxies: ['NodeA', 'NodeB'] }}),
  /static config\\.proxies is missing or empty/i
);
assert.throws(
  () => main(
    {{ proxies: [], 'proxy-providers': {{ sub: {{ type: 'http' }} }}, rules: [] }},
    {{ group: 'Claude-Shield', proxies: ['UnknownProviderNode', 'NodeB'] }}
  ),
  /static config\\.proxies is missing or empty/i
);

// Unknown proxy node MUST throw when config.proxies is populated
assert.throws(
  () => main(sample, {{ group: 'Claude-Shield', proxies: ['NonExistentNode', 'NodeB'] }}),
  /not found in config\\.proxies/i
);

// Explicit lockdown mode (empty array) works even without proxies
const locked = main({{ rules: [] }}, {{ group: 'Claude-Shield', proxies: [] }});
assert.deepStrictEqual(locked['proxy-groups'][0].proxies, ['REJECT']);
assert.strictEqual(locked['proxy-groups'][0]['empty-fallback'], 'REJECT');

// Valid config is idempotent
const once = main(sample, {{ group: 'Claude-Shield', proxies: ['NodeA', 'NodeB'] }});
const twice = main(once, {{ group: 'Claude-Shield', proxies: ['NodeA', 'NodeB'] }});
assert.deepStrictEqual(twice, once);
assert.strictEqual(twice.listeners.find(l => l.name === 'claude-only').port, CLAUDE_PORT);
assert.deepStrictEqual(twice['proxy-groups'].find(g => g.name === 'Claude-Shield').proxies, ['NodeA', 'NodeB', 'REJECT']);

// JS template rejects UDP for every matched process and domain before any group rule
const jsTopRules = once.rules.slice(0, once.rules.length - 1);
const jsGroupIdx = jsTopRules.findIndex(r => r.endsWith(',Claude-Shield'));
assert.ok(jsGroupIdx > 0, 'expected UDP reject rules before first group rule');
const expectedMatchers = {json.dumps(expected_matchers)};
for (const m of expectedMatchers) {{
  const udpRule = `AND,((NETWORK,UDP),(${{m}})),REJECT`;
  const idx = jsTopRules.indexOf(udpRule);
  assert.ok(idx >= 0 && idx < jsGroupIdx, `missing or misordered UDP reject rule: ${{udpRule}}`);
  assert.ok(jsTopRules.includes(`${{m}},Claude-Shield`), `missing group rule for ${{m}}`);
}}
assert.throws(() => main(
  {{proxies: [{{name: 'No tunnel', type: 'direct'}}, {{name: 'NodeB'}}]}},
  {{group: 'Claude-Shield', proxies: ['No tunnel', 'NodeB']}}
), /non-proxy outbound/);
assert.throws(() => main(
  {{proxies: [{{name: 'NodeA'}}, {{name: 'NodeB'}}, {{name: 'NodeC'}}]}},
  {{group: 'Claude-Shield', proxies: ['NodeA', 'NodeB', 'NodeC']}}
), /exactly two distinct/);
for (const nodes of [['NodeA'], ['NodeA', 'NodeA'], ['NodeA', 'NodeB', 'DIRECT']]) {{
  assert.throws(() => main(sample, {{ group: 'Claude-Shield', proxies: nodes }}), /exactly two distinct/);
}}
assert.throws(() => main(sample, {{ group: 'Claude-Shield', proxies: ['NodeA', 'DIRECT'] }}), /built-in/);
for (const chained of ['NodeA', 'NodeB']) {{
  const profile = {{
    ...sample,
    proxies: sample.proxies.map(node => node.name === chained ? {{...node, 'dialer-proxy': 'SharedPool'}} : node),
    'proxy-groups': [{{name: 'SharedPool', type: 'select', proxies: ['NodeA']}}],
  }};
  assert.throws(() => main(profile, {{ group: 'Claude-Shield', proxies: ['NodeA', 'NodeB'] }}), /dialer-proxy/);
}}
const expectedYamlRules = {json.dumps([r.replace("<YOUR_CLAUDE_FAIL_CLOSED_GROUP>", "Claude-Shield") for r in sections["+rules"]])};
assert.deepStrictEqual(jsTopRules, expectedYamlRules, 'JS and YAML top rules must match');
"""
        run_js = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, check=False)
        self.assertEqual(run_js.returncode, 0, run_js.stderr)

        # 3. lulu-rules.template.json
        lulu_tpl = json.loads((TEMPLATES_DIR / "lulu-rules.template.json").read_text(encoding="utf-8"))
        self.assertEqual(lulu_tpl["purpose"], "reference-rule-spec-and-audit-baseline")
        self.assertIs(lulu_tpl["preferences"]["allowLocalHost"], False)
        rules_by_key = {entry["key"]: entry["entries"] for entry in lulu_tpl["rules"]}
        for ident in ALLOW_PROXY_IDENTITIES + BLOCK_ALL_IDENTITIES:
            self.assertIn(ident, rules_by_key)
        for dir_key in ("/Applications/Claude.app/*", "<HOME>/Library/Application Support/Claude/claude-code/*"):
            self.assertTrue(all(e["action"] == "block" for e in rules_by_key[dir_key]))

    def test_pac_template_execution_and_audit_validation(self):
        pac_path = TEMPLATES_DIR / "clash-party.pac"
        self.assertTrue(pac_path.is_file(), "Missing templates/clash-party.pac")
        syntax = subprocess.run(
            ["node", "-e", 'new (require("vm").Script)(require("fs").readFileSync(process.argv[1], "utf8"))', str(pac_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        node_eval = f"""
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync({json.dumps(str(pac_path))}, 'utf8');
const ctx = {{}};
vm.createContext(ctx);
vm.runInContext(code, ctx);
const fn = ctx.FindProxyForURL;
assert.strictEqual(typeof fn, 'function');

for (const directHost of ['localhost', '127.0.0.1', '::1', 'printer.local', 'intranet', '10.0.0.0', '172.16.0.0', [192, 168, 0, 0].join('.'), '169.254.0.0', '100.64.0.0', '100.127.255.255', 'fc00::', 'fe80::']) {{
  assert.strictEqual(fn('https://' + directHost + '/', directHost), 'DIRECT', 'Expected DIRECT for ' + directHost);
}}

const failClosedHosts = [
  'claude.ai', 'console.claude.ai', 'claude.com', 'anthropic.com', 'api.anthropic.com',
  'claudeusercontent.com', 'claudemcpclient.com', 'claudemcpcontent.com',
  'siftscience.com', 'cdn.siftscience.com', 'net.coffee', 'ip.net.coffee',
  'hcaptcha.com', 'accounts.google.com', 'waa-pa.clients6.google.com',
  'fcmtoken.googleapis.com', 'firebaseinstallations.googleapis.com',
  'firebaselogging.googleapis.com', 'iid.googleapis.com',
  'device-provisioning.googleapis.com', 'crashlyticsreports-pa.googleapis.com',
  'mcp.stripe.com',
  'challenges.cloudflare.com', 'arkoselabs.com', 'datadoghq.com', 'http-intake.logs.datadoghq.com',
  'statsig.com', 'statsigapi.net', 'growthbook.io', 'intercom.io', 'intercom.com',
];
for (const h of failClosedHosts) {{
  const res = fn('https://' + h + '/', h);
  assert.strictEqual(res, 'PROXY 127.0.0.1:17896', 'Expected fail-closed proxy for ' + h + ', got ' + res);
  assert.ok(!/DIRECT/i.test(res), 'DIRECT fallback forbidden for ' + h);
}}

const general = 'PROXY 127.0.0.1:17890; SOCKS5 127.0.0.1:17890; DIRECT';
for (const host of ['example.com', 'githubcopilot.com', 'grok.com', 'x.ai', '100.128.0.0']) {{
  assert.strictEqual(fn('https://' + host + '/', host), general);
}}
assert.strictEqual(code.split('%mixed-port%').length, 2, 'Use one mixed-port placeholder');
vm.runInContext(code.replace('%mixed-port%', '17990'), ctx);
assert.strictEqual(ctx.FindProxyForURL('https://example.com/', 'example.com'), 'PROXY 127.0.0.1:17990; SOCKS5 127.0.0.1:17990; DIRECT');
assert.strictEqual(ctx.FindProxyForURL('https://claude.ai/', 'claude.ai'), 'PROXY 127.0.0.1:17896');
"""
        run_pac = subprocess.run(["node", "-e", node_eval], capture_output=True, text=True, check=False)
        self.assertEqual(run_pac.returncode, 0, run_pac.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # 1. Valid PAC file in --offline mode -> PASS
            res_ok = fx.run_audit("--offline", "--pac-file", str(pac_path), "--json")
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)
            pac_check = next(c for c in json.loads(res_ok.stdout)["checks"] if c["id"] == "pac")
            self.assertEqual(pac_check["status"], "pass")
            self.assertFalse(pac_check["details"]["hasDirectFallbackOnClaudeProxy"])

            # 2. PAC file with DIRECT fallback on 127.0.0.1:17896 -> MUST FAIL
            bad_direct_pac = Path(tmp) / "bad-direct.pac"
            bad_direct_pac.write_text(
                pac_path.read_text(encoding="utf-8").replace(
                    '"PROXY 127.0.0.1:17896"',
                    '"PROXY 127.0.0.1:17896; DIRECT"',
                ),
                encoding="utf-8",
            )
            res_bad_direct = fx.run_audit("--offline", "--pac-file", str(bad_direct_pac), "--json")
            self.assertEqual(res_bad_direct.returncode, 1)
            self.assertIn("DIRECT fallback", res_bad_direct.stdout)

            # 3. PAC file missing a core Anthropic domain -> MUST FAIL
            missing_domain_pac = Path(tmp) / "missing-domain.pac"
            missing_domain_pac.write_text(
                pac_path.read_text(encoding="utf-8").replace('"claude.ai",', ""),
                encoding="utf-8",
            )
            res_missing = fx.run_audit("--offline", "--pac-file", str(missing_domain_pac), "--json")
            self.assertEqual(res_missing.returncode, 1)
            self.assertIn("missing 1 core Anthropic domain", res_missing.stdout)

            # 4. Older valid 18-domain PAC missing the 8 newly recommended verification/telemetry domains -> WARN (exit 0)
            legacy_pac = Path(tmp) / "legacy-18.pac"
            legacy_text = pac_path.read_text(encoding="utf-8")
            for dom in (
                "challenges.cloudflare.com",
                "arkoselabs.com",
                "datadoghq.com",
                "statsig.com",
                "statsigapi.net",
                "growthbook.io",
                "intercom.io",
                "intercom.com",
            ):
                legacy_text = legacy_text.replace(f'"{dom}"', '"placeholder.invalid"')
            legacy_pac.write_text(legacy_text, encoding="utf-8")
            res_legacy = fx.run_audit("--offline", "--pac-file", str(legacy_pac), "--json")
            self.assertEqual(res_legacy.returncode, 0, res_legacy.stdout + res_legacy.stderr)
            pac_legacy = next(c for c in json.loads(res_legacy.stdout)["checks"] if c["id"] == "pac")
            self.assertEqual(pac_legacy["status"], "warn")
            self.assertEqual(pac_legacy["details"]["missingRecommendedDomainsCount"], 8)

            # 5. Online mode with scutil ProxyAutoConfigEnable=0 -> MUST FAIL
            fx.set_scutil_pac(enabled=False)
            res_scutil = fx.run_audit("--json")
            self.assertEqual(res_scutil.returncode, 1)
            self.assertIn("ProxyAutoConfigEnable != 1", res_scutil.stdout)

    def test_telemetry_env_and_stale_versions_checks(self):
        all_telemetry_flags = {
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "DISABLE_TELEMETRY": "1",
            "DISABLE_ERROR_REPORTING": "true",
            "DISABLE_AUTOUPDATER": "1",
            "DO_NOT_TRACK": "1",
            "DISABLE_GROWTHBOOK": "1",
            "CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS": "1",
            "DISABLE_FEEDBACK_COMMAND": "true",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # 1. Default settings (0/8 privacy flags) -> telemetry_env WARN, stale_versions PASS, overall PASS (exit 0)
            res_def = fx.run_audit("--offline", "--json")
            self.assertEqual(res_def.returncode, 0, res_def.stdout)
            data_def = json.loads(res_def.stdout)
            tel_def = next(c for c in data_def["checks"] if c["id"] == "telemetry_env")
            self.assertEqual(tel_def["status"], "warn")
            self.assertEqual(tel_def["details"]["enabledCount"], 0)
            self.assertEqual(tel_def["details"]["totalCount"], 8)
            self.assertIn("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", tel_def["summary"])
            self.assertIn("CLAUDE_CODE_DISABLE_FEATURE_FLAGS", tel_def["summary"])
            self.assertIn("DISABLE_GROWTHBOOK", tel_def["summary"])
            self.assertIn("non-Anthropic ANTHROPIC_BASE_URL", tel_def["summary"])
            self.assertNotIn("requires telemetry ON", tel_def["summary"])
            self.assertNotIn("refuses to start", tel_def["summary"])
            self.assertEqual(
                tel_def["details"]["remoteControlNote"],
                "claude remote-control is unavailable with CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC, "
                "CLAUDE_CODE_DISABLE_FEATURE_FLAGS, DISABLE_GROWTHBOOK, or non-Anthropic ANTHROPIC_BASE_URL",
            )
            self.assertNotIn("v2.1.283", tel_def["summary"])
            self.assertNotIn("Trusted Devices", tel_def["summary"])
            sv_def = next(c for c in data_def["checks"] if c["id"] == "stale_versions")
            self.assertEqual(sv_def["status"], "pass")
            self.assertEqual(sv_def["details"]["staleCount"], 0)

            # 2. Partial flags + secret value in a telemetry key -> WARN, secret NEVER echoed, non-"1"/"true" is False
            secret_marker = "SECRET_TELEMETRY_VAL_881122"
            fx.write_settings(
                extra_env={
                    "DISABLE_TELEMETRY": "1",
                    "DO_NOT_TRACK": "true",
                    "DISABLE_AUTOUPDATER": secret_marker,
                }
            )
            res_part = fx.run_audit("--offline", "--json")
            self.assertEqual(res_part.returncode, 0, res_part.stdout)
            self.assertNotIn(secret_marker, res_part.stdout + res_part.stderr)
            tel_part = next(c for c in json.loads(res_part.stdout)["checks"] if c["id"] == "telemetry_env")
            self.assertEqual(tel_part["status"], "warn")
            self.assertEqual(tel_part["details"]["enabledCount"], 2)
            self.assertTrue(tel_part["details"]["flags"]["DISABLE_TELEMETRY"])
            self.assertTrue(tel_part["details"]["flags"]["DO_NOT_TRACK"])
            self.assertFalse(tel_part["details"]["flags"]["DISABLE_AUTOUPDATER"])

            # 3. All 8/8 flags enabled -> PASS
            fx.write_settings(extra_env=all_telemetry_flags)
            res_all = fx.run_audit("--offline", "--json")
            self.assertEqual(res_all.returncode, 0, res_all.stdout)
            tel_all = next(c for c in json.loads(res_all.stdout)["checks"] if c["id"] == "telemetry_env")
            self.assertEqual(tel_all["status"], "pass")
            self.assertEqual(tel_all["details"]["enabledCount"], 8)

            # 4. Stale unlinked binaries in versions dir -> WARN (overall still PASS)
            fx.claude_versions_dir.mkdir(parents=True, exist_ok=True)
            (fx.claude_versions_dir / "2.1.120").write_text("old-bin", encoding="utf-8")
            (fx.claude_versions_dir / "2.1.121").write_text("old-bin", encoding="utf-8")
            # Symlink active claude binary inside versions dir to verify active version is NOT flagged as stale
            (fx.claude_versions_dir / "2.1.358").symlink_to(fx.bin_dir / "claude")
            res_stale = fx.run_audit("--offline", "--json")
            self.assertEqual(res_stale.returncode, 0, res_stale.stdout)
            sv_stale = next(c for c in json.loads(res_stale.stdout)["checks"] if c["id"] == "stale_versions")
            self.assertEqual(sv_stale["status"], "warn")
            self.assertEqual(sv_stale["details"]["totalCount"], 3)
            self.assertEqual(sv_stale["details"]["staleCount"], 2)
            self.assertEqual(sv_stale["details"]["staleVersions"], ["2.1.120", "2.1.121"])

            # 5. Remove stale binaries leaving only active symlink -> PASS
            (fx.claude_versions_dir / "2.1.120").unlink()
            (fx.claude_versions_dir / "2.1.121").unlink()
            res_clean = fx.run_audit("--offline", "--json")
            self.assertEqual(res_clean.returncode, 0, res_clean.stdout)
            sv_clean = next(c for c in json.loads(res_clean.stdout)["checks"] if c["id"] == "stale_versions")
            self.assertEqual(sv_clean["status"], "pass")
            self.assertEqual(sv_clean["details"]["staleCount"], 0)

    def test_hosts_file_check_core_related_boundaries_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # 1. Comments, inline comments, unrelated domains, and near-miss names -> PASS
            fx.write_hosts(
                "# 127.0.0.1 claude.ai\n"
                "127.0.0.1 localhost notclaude.ai evilclaude.com claude.ai.example.com\n"
                "::1 localhost # trailing comment\n"
                "192.0.2.10 example.com\n"
                "127.0.0.1\n"
            )
            res_clean = fx.run_audit("--offline", "--json")
            self.assertEqual(res_clean.returncode, 0, res_clean.stdout + res_clean.stderr)
            hosts_clean = next(c for c in json.loads(res_clean.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_clean["status"], "pass")
            self.assertEqual(hosts_clean["details"]["coreMatchCount"], 0)
            self.assertEqual(hosts_clean["details"]["relatedMatchCount"], 0)

            # 1b. Lines whose first column is not a valid IPv4 or IPv6 (with optional %scope) -> ignored, never fail/warn
            fx.write_hosts(
                "claude.ai 127.0.0.1\n"
                "not-an-ip claude.ai statsig.com\n"
                "127.0.0.1.1 claude.ai\n"
                "127.0.0.1%lo claude.ai\n"
                "fe80::1% claude.ai\n"
                "999.1.1.1 anthropic.com\n"
            )
            res_invalid_ip = fx.run_audit("--offline", "--json")
            self.assertEqual(res_invalid_ip.returncode, 0, res_invalid_ip.stdout)
            hosts_invalid_ip = next(c for c in json.loads(res_invalid_ip.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_invalid_ip["status"], "pass")
            self.assertEqual(hosts_invalid_ip["details"]["entryCount"], 0)
            self.assertEqual(hosts_invalid_ip["details"]["coreMatchCount"], 0)
            self.assertEqual(hosts_invalid_ip["details"]["relatedMatchCount"], 0)

            # 1c. Valid IPv6 with %scope and plain IPv6 are counted
            fx.write_hosts("fe80::1%lo0 claude.ai\n::1 statsig.com\n")
            res_scoped = fx.run_audit("--offline", "--json")
            self.assertEqual(res_scoped.returncode, 1, res_scoped.stdout)
            hosts_scoped = next(c for c in json.loads(res_scoped.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_scoped["status"], "fail")
            self.assertEqual(hosts_scoped["details"]["coreMatches"], ["claude.ai"])
            self.assertEqual(hosts_scoped["details"]["relatedMatches"], ["statsig.com"])
            self.assertEqual(hosts_scoped["details"]["entryCount"], 2)

            # 1d. UTF-8 BOM first line: core domain fails, related domain warns (never silently skipped)
            fx.hosts_path.write_bytes(b"\xef\xbb\xbf127.0.0.1 claude.ai\n")
            res_bom_core = fx.run_audit("--offline", "--json")
            self.assertEqual(res_bom_core.returncode, 1, res_bom_core.stdout)
            hosts_bom_core = next(c for c in json.loads(res_bom_core.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_bom_core["status"], "fail")
            self.assertEqual(hosts_bom_core["details"]["coreMatches"], ["claude.ai"])
            self.assertEqual(hosts_bom_core["details"]["entryCount"], 1)

            fx.hosts_path.write_bytes(b"\xef\xbb\xbf127.0.0.1 statsig.com\n")
            res_bom_related = fx.run_audit("--offline", "--json")
            self.assertEqual(res_bom_related.returncode, 0, res_bom_related.stdout)
            hosts_bom_related = next(
                c for c in json.loads(res_bom_related.stdout)["checks"] if c["id"] == "hosts_file"
            )
            self.assertEqual(hosts_bom_related["status"], "warn")
            self.assertEqual(hosts_bom_related["details"]["relatedMatches"], ["statsig.com"])
            self.assertEqual(hosts_bom_related["details"]["entryCount"], 1)

            # 1e. CRLF, tabs, mixed case, trailing dot, multiple aliases, and invalid lines in one file
            fx.hosts_path.write_bytes(
                b"# comment\r\n"
                b"127.0.0.1\tLOGIN.CLAUDE.AI.\tstatsig.com\t# inline comment\r\n"
                b"not-an-ip claude.com\r\n"
                b"fe80::1%lo0 anthropic.com\r\n"
                b"127.0.0.1%lo claude.ai\r\n"
            )
            res_combo = fx.run_audit("--offline", "--json")
            self.assertEqual(res_combo.returncode, 1, res_combo.stdout)
            hosts_combo = next(c for c in json.loads(res_combo.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_combo["status"], "fail")
            self.assertEqual(hosts_combo["details"]["coreMatches"], ["anthropic.com", "login.claude.ai"])
            self.assertEqual(hosts_combo["details"]["relatedMatches"], ["statsig.com"])
            self.assertEqual(hosts_combo["details"]["entryCount"], 3)

            # 1f. Non-UTF-8 bytes are replaced rather than aborting the scan
            fx.hosts_path.write_bytes(
                b"127.0.0.1 localhost # \xff\xfe\n"
                b"127.0.0.1 claude.ai # \xff\n"
            )
            res_nonutf8 = fx.run_audit("--offline", "--json")
            self.assertEqual(res_nonutf8.returncode, 1, res_nonutf8.stdout)
            hosts_nonutf8 = next(c for c in json.loads(res_nonutf8.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_nonutf8["status"], "fail")
            self.assertEqual(hosts_nonutf8["details"]["coreMatches"], ["claude.ai"])

            # 2. Empty hosts file -> PASS with zero scanned entries
            fx.write_hosts("")
            res_empty = fx.run_audit("--offline", "--json")
            self.assertEqual(res_empty.returncode, 0, res_empty.stdout)
            hosts_empty = next(c for c in json.loads(res_empty.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_empty["status"], "pass")
            self.assertEqual(hosts_empty["details"]["entryCount"], 0)

            # 3. Core domain exact/subdomain, case-insensitive, multi-alias, inline comment -> FAIL
            fx.write_hosts("127.0.0.1 API.ANTHROPIC.COM console.anthropic.com # inline\n")
            res_core = fx.run_audit("--offline", "--json")
            self.assertEqual(res_core.returncode, 1, res_core.stdout)
            hosts_core = next(c for c in json.loads(res_core.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_core["status"], "fail")
            self.assertEqual(hosts_core["details"]["coreMatches"], ["api.anthropic.com", "console.anthropic.com"])
            self.assertIn("core Claude domain", hosts_core["summary"])

            # Trailing dot and uppercase core domain still fail
            fx.write_hosts("127.0.0.1 claude.ai.\n127.0.0.1 WWW.CLAUDE.COM\n")
            res_dot = fx.run_audit("--offline", "--json")
            self.assertEqual(res_dot.returncode, 1, res_dot.stdout)
            hosts_dot = next(c for c in json.loads(res_dot.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_dot["status"], "fail")
            self.assertEqual(hosts_dot["details"]["coreMatches"], ["claude.ai", "www.claude.com"])

            # 4. Related domain only -> WARN (exit 0)
            fx.write_hosts("127.0.0.1 statsig.com\n")
            res_related = fx.run_audit("--offline", "--json")
            self.assertEqual(res_related.returncode, 0, res_related.stdout)
            hosts_related = next(c for c in json.loads(res_related.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_related["status"], "warn")
            self.assertEqual(hosts_related["details"]["relatedMatches"], ["statsig.com"])
            self.assertEqual(hosts_related["details"]["coreMatchCount"], 0)

            # Core and related together -> FAIL, both recorded
            fx.write_hosts("127.0.0.1 statsig.com claude.ai\n")
            res_both = fx.run_audit("--offline", "--json")
            self.assertEqual(res_both.returncode, 1, res_both.stdout)
            hosts_both = next(c for c in json.loads(res_both.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_both["status"], "fail")
            self.assertEqual(hosts_both["details"]["coreMatches"], ["claude.ai"])
            self.assertEqual(hosts_both["details"]["relatedMatches"], ["statsig.com"])

            # 5. Missing hosts file -> UNVERIFIED (never pass)
            fx.hosts_path.unlink()
            res_missing = fx.run_audit("--offline", "--json")
            self.assertEqual(res_missing.returncode, 3, res_missing.stdout)
            hosts_missing = next(c for c in json.loads(res_missing.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_missing["status"], "unverified")
            self.assertFalse(hosts_missing["details"]["readable"])
            self.assertEqual(hosts_missing["details"]["reason"], "missing")

            # 6. Directory path -> UNVERIFIED
            fx.hosts_path.mkdir()
            res_dir = fx.run_audit("--offline", "--json")
            self.assertEqual(res_dir.returncode, 3, res_dir.stdout)
            hosts_dir = next(c for c in json.loads(res_dir.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_dir["status"], "unverified")
            self.assertEqual(hosts_dir["details"]["reason"], "not_regular_file")
            fx.hosts_path.rmdir()

            # 7. Unreadable file (permission denied) -> UNVERIFIED
            fx.write_hosts("127.0.0.1 localhost\n")
            if hasattr(os, "geteuid") and os.geteuid() != 0:
                fx.hosts_path.chmod(0)
                try:
                    res_unreadable = fx.run_audit("--offline", "--json")
                    self.assertEqual(res_unreadable.returncode, 3, res_unreadable.stdout)
                    hosts_unreadable = next(
                        c for c in json.loads(res_unreadable.stdout)["checks"] if c["id"] == "hosts_file"
                    )
                    self.assertEqual(hosts_unreadable["status"], "unverified")
                    self.assertEqual(hosts_unreadable["details"]["reason"], "unreadable")
                finally:
                    fx.hosts_path.chmod(0o600)

            # 8. Environment variable override AUDIT_HOSTS_FILE works when CLI flag is omitted
            env_hosts = Path(tmp) / "env-hosts"
            env_hosts.write_text("127.0.0.1 anthropic.com\n", encoding="utf-8")
            res_env = fx.run_audit(
                "--offline",
                "--json",
                hosts_file_override=False,
                extra_env={"AUDIT_HOSTS_FILE": str(env_hosts)},
            )
            self.assertEqual(res_env.returncode, 1, res_env.stdout)
            hosts_env = next(c for c in json.loads(res_env.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_env["status"], "fail")
            self.assertEqual(hosts_env["details"]["coreMatches"], ["anthropic.com"])

            # 9. Symlink to a regular hosts file is followed and readable
            symlink_target = Path(tmp) / "symlink-hosts"
            symlink_target.write_text("127.0.0.1 claude.ai\n", encoding="utf-8")
            symlink_hosts = Path(tmp) / "hosts-link"
            symlink_hosts.symlink_to(symlink_target)
            res_symlink = fx.run_audit("--offline", "--json", hosts_file_override=symlink_hosts)
            self.assertEqual(res_symlink.returncode, 1, res_symlink.stdout)
            hosts_symlink = next(c for c in json.loads(res_symlink.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_symlink["status"], "fail")
            self.assertEqual(hosts_symlink["details"]["coreMatches"], ["claude.ai"])

            # 10. Non-regular file (FIFO) -> UNVERIFIED without blocking
            if hasattr(os, "mkfifo"):
                fifo_hosts = Path(tmp) / "hosts-fifo"
                os.mkfifo(fifo_hosts)
                res_fifo = fx.run_audit("--offline", "--json", hosts_file_override=fifo_hosts)
                self.assertEqual(res_fifo.returncode, 3, res_fifo.stdout)
                hosts_fifo = next(c for c in json.loads(res_fifo.stdout)["checks"] if c["id"] == "hosts_file")
                self.assertEqual(hosts_fifo["status"], "unverified")
                self.assertEqual(hosts_fifo["details"]["reason"], "not_regular_file")

            # 11. File larger than 16 MiB -> UNVERIFIED with reason
            big_hosts = Path(tmp) / "hosts-too-large"
            with open(big_hosts, "wb") as fh:
                fh.truncate(16 * 1024 * 1024 + 1)
            res_big = fx.run_audit("--offline", "--json", hosts_file_override=big_hosts)
            self.assertEqual(res_big.returncode, 3, res_big.stdout)
            hosts_big = next(c for c in json.loads(res_big.stdout)["checks"] if c["id"] == "hosts_file")
            self.assertEqual(hosts_big["status"], "unverified")
            self.assertEqual(hosts_big["details"]["reason"], "too_large")

    def test_telemetry_zero_or_false_values_and_boolean_semantics(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # 1. Truthy spellings accepted for standard booleans; all 8/8 -> PASS
            fx.write_settings(
                extra_env={
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                    "DISABLE_TELEMETRY": "true",
                    "DISABLE_ERROR_REPORTING": "yes",
                    "DISABLE_AUTOUPDATER": "on",
                    "DO_NOT_TRACK": "TRUE",
                    "DISABLE_GROWTHBOOK": "yes",
                    "CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS": "1",
                    "DISABLE_FEEDBACK_COMMAND": "true",
                }
            )
            res_truthy = fx.run_audit("--offline", "--json")
            self.assertEqual(res_truthy.returncode, 0, res_truthy.stdout)
            tel_truthy = next(c for c in json.loads(res_truthy.stdout)["checks"] if c["id"] == "telemetry_env")
            self.assertEqual(tel_truthy["status"], "pass")
            self.assertEqual(tel_truthy["details"]["enabledCount"], 8)
            self.assertEqual(tel_truthy["details"]["nonEmptyFalseLikeKeys"], [])
            self.assertEqual(tel_truthy["details"]["booleanFalseLikeKeys"], [])

            # 2. 0/false values on non-empty semantics keys still disable -> counted enabled, but WARN
            fx.write_settings(
                extra_env={
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "false",
                    "DISABLE_TELEMETRY": "0",
                    "DISABLE_ERROR_REPORTING": "NO",
                    "DISABLE_AUTOUPDATER": "on",
                    "DO_NOT_TRACK": "yes",
                    "DISABLE_GROWTHBOOK": "TRUE",
                    "CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS": "1",
                    "DISABLE_FEEDBACK_COMMAND": "1",
                }
            )
            res_nonempty = fx.run_audit("--offline", "--json")
            self.assertEqual(res_nonempty.returncode, 0, res_nonempty.stdout)
            tel_nonempty = next(c for c in json.loads(res_nonempty.stdout)["checks"] if c["id"] == "telemetry_env")
            self.assertEqual(tel_nonempty["status"], "warn")
            self.assertEqual(tel_nonempty["details"]["enabledCount"], 8)
            self.assertTrue(tel_nonempty["details"]["flags"]["DISABLE_TELEMETRY"])
            self.assertTrue(tel_nonempty["details"]["flags"]["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"])
            self.assertTrue(tel_nonempty["details"]["flags"]["DISABLE_ERROR_REPORTING"])
            self.assertEqual(
                tel_nonempty["details"]["nonEmptyFalseLikeKeys"],
                ["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "DISABLE_TELEMETRY", "DISABLE_ERROR_REPORTING"],
            )
            self.assertEqual(tel_nonempty["details"]["booleanFalseLikeKeys"], [])
            self.assertIn(
                "DISABLE_TELEMETRY is set to 0, false, no, or off but still turns telemetry off; unset it to turn telemetry on",
                tel_nonempty["summary"],
            )
            self.assertIn(
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC is set to 0, false, no, or off but still turns nonessential traffic off",
                tel_nonempty["summary"],
            )
            self.assertIn(
                "DISABLE_ERROR_REPORTING is set to 0, false, no, or off but still turns error reporting off",
                tel_nonempty["summary"],
            )
            self.assertNotIn("=0", tel_nonempty["summary"])
            self.assertNotIn("=false", tel_nonempty["summary"])

            # 3. 0/false values on standard booleans leave features on -> not counted, WARN
            fx.write_settings(
                extra_env={
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                    "DISABLE_TELEMETRY": "1",
                    "DISABLE_ERROR_REPORTING": "1",
                    "DISABLE_AUTOUPDATER": "false",
                    "DO_NOT_TRACK": "0",
                    "DISABLE_GROWTHBOOK": "no",
                    "CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS": "1",
                    "DISABLE_FEEDBACK_COMMAND": "off",
                }
            )
            res_boolean = fx.run_audit("--offline", "--json")
            self.assertEqual(res_boolean.returncode, 0, res_boolean.stdout)
            tel_boolean = next(c for c in json.loads(res_boolean.stdout)["checks"] if c["id"] == "telemetry_env")
            self.assertEqual(tel_boolean["status"], "warn")
            self.assertEqual(tel_boolean["details"]["enabledCount"], 4)
            self.assertFalse(tel_boolean["details"]["flags"]["DO_NOT_TRACK"])
            self.assertFalse(tel_boolean["details"]["flags"]["DISABLE_AUTOUPDATER"])
            self.assertFalse(tel_boolean["details"]["flags"]["DISABLE_GROWTHBOOK"])
            self.assertFalse(tel_boolean["details"]["flags"]["DISABLE_FEEDBACK_COMMAND"])
            self.assertEqual(
                tel_boolean["details"]["booleanFalseLikeKeys"],
                ["DISABLE_AUTOUPDATER", "DO_NOT_TRACK", "DISABLE_GROWTHBOOK", "DISABLE_FEEDBACK_COMMAND"],
            )
            self.assertIn(
                "DO_NOT_TRACK is set to 0, false, no, or off but leaves telemetry on; set it to 1 to opt out",
                tel_boolean["summary"],
            )
            self.assertIn(
                "DISABLE_AUTOUPDATER is set to 0, false, no, or off but leaves auto-updates on",
                tel_boolean["summary"],
            )
            self.assertIn(
                "DISABLE_GROWTHBOOK is set to 0, false, no, or off but leaves feature-flag fetching on",
                tel_boolean["summary"],
            )
            self.assertIn(
                "DISABLE_FEEDBACK_COMMAND is set to 0, false, no, or off but leaves /feedback on",
                tel_boolean["summary"],
            )
            self.assertNotIn("=0", tel_boolean["summary"])
            self.assertNotIn("=false", tel_boolean["summary"])

            # 4. Arbitrary non-empty values on non-empty semantics keys count as effective, never echoed
            secret_marker = "SECRET_NONEMPTY_TELEMETRY_VALUE_5544"
            fx.write_settings(
                extra_env={
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                    "DISABLE_TELEMETRY": secret_marker,
                    "DISABLE_ERROR_REPORTING": "1",
                    "DISABLE_AUTOUPDATER": "1",
                    "DO_NOT_TRACK": "1",
                    "DISABLE_GROWTHBOOK": "1",
                    "CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS": "1",
                    "DISABLE_FEEDBACK_COMMAND": "1",
                }
            )
            res_secret = fx.run_audit("--offline", "--json")
            self.assertEqual(res_secret.returncode, 0, res_secret.stdout)
            self.assertNotIn(secret_marker, res_secret.stdout + res_secret.stderr)
            tel_secret = next(c for c in json.loads(res_secret.stdout)["checks"] if c["id"] == "telemetry_env")
            self.assertEqual(tel_secret["status"], "pass")
            self.assertTrue(tel_secret["details"]["flags"]["DISABLE_TELEMETRY"])

            # 5. Empty/whitespace value turns non-empty semantics key off (missing)
            fx.write_settings(
                extra_env={
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                    "DISABLE_TELEMETRY": "   ",
                    "DISABLE_ERROR_REPORTING": "1",
                    "DISABLE_AUTOUPDATER": "1",
                    "DO_NOT_TRACK": "1",
                    "DISABLE_GROWTHBOOK": "1",
                    "CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS": "1",
                    "DISABLE_FEEDBACK_COMMAND": "1",
                }
            )
            res_empty = fx.run_audit("--offline", "--json")
            self.assertEqual(res_empty.returncode, 0, res_empty.stdout)
            tel_empty = next(c for c in json.loads(res_empty.stdout)["checks"] if c["id"] == "telemetry_env")
            self.assertEqual(tel_empty["status"], "warn")
            self.assertFalse(tel_empty["details"]["flags"]["DISABLE_TELEMETRY"])
            self.assertEqual(tel_empty["details"]["enabledCount"], 7)
            self.assertEqual(tel_empty["details"]["nonEmptyFalseLikeKeys"], [])

            # 6. Non-string JSON values (true/false/1/0/null) are listed by key and warned, never echoed
            fx.write_settings(
                extra_env={
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": True,
                    "DISABLE_TELEMETRY": 1,
                    "DISABLE_ERROR_REPORTING": False,
                    "DISABLE_AUTOUPDATER": 0,
                    "DO_NOT_TRACK": None,
                    "DISABLE_GROWTHBOOK": "1",
                    "CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS": "1",
                    "DISABLE_FEEDBACK_COMMAND": "1",
                }
            )
            res_nonstring = fx.run_audit("--offline", "--json")
            self.assertEqual(res_nonstring.returncode, 0, res_nonstring.stdout)
            tel_nonstring = next(c for c in json.loads(res_nonstring.stdout)["checks"] if c["id"] == "telemetry_env")
            self.assertEqual(tel_nonstring["status"], "warn")
            self.assertEqual(
                tel_nonstring["details"]["nonStringKeys"],
                [
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
                    "DISABLE_TELEMETRY",
                    "DISABLE_ERROR_REPORTING",
                    "DISABLE_AUTOUPDATER",
                    "DO_NOT_TRACK",
                ],
            )
            self.assertEqual(tel_nonstring["details"]["enabledCount"], 3)
            for key in tel_nonstring["details"]["nonStringKeys"]:
                self.assertFalse(tel_nonstring["details"]["flags"][key])
                self.assertIn(f"{key} value is not a string; cannot determine whether it takes effect", tel_nonstring["summary"])
            self.assertIn("DO_NOT_TRACK value is not a string; cannot determine whether it takes effect", tel_nonstring["summary"])
            self.assertNotIn("None", tel_nonstring["summary"])

    def test_anthropic_base_url_categories_and_sanitization(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # 1. Unset -> PASS
            res_unset = fx.run_audit("--offline", "--json")
            self.assertEqual(res_unset.returncode, 0, res_unset.stdout)
            base_unset = next(c for c in json.loads(res_unset.stdout)["checks"] if c["id"] == "anthropic_base_url")
            self.assertEqual(base_unset["status"], "pass")
            self.assertEqual(base_unset["details"]["domainCategory"], "unset")
            self.assertFalse(base_unset["details"]["configured"])

            # 2. Official Anthropic API host -> PASS
            fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": "https://api.anthropic.com/v1/"})
            res_official = fx.run_audit("--offline", "--json")
            self.assertEqual(res_official.returncode, 0, res_official.stdout)
            base_official = next(
                c for c in json.loads(res_official.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_official["status"], "pass")
            self.assertEqual(base_official["details"]["domainCategory"], "official")
            self.assertEqual(base_official["details"]["categoriesBySource"], {"settings_env": "official"})

            # 2b. Valid official spellings preserved: :443, uppercase, trailing dot, outer whitespace, userinfo
            for label, value in (
                ("port-443", "https://api.anthropic.com:443/v1"),
                ("uppercase", "HTTPS://API.ANTHROPIC.COM/v1"),
                ("trailing-dot", "https://api.anthropic.com./v1"),
                ("outer-whitespace", "  https://api.anthropic.com/v1  "),
                ("userinfo", "https://user@api.anthropic.com/v1"),
            ):
                fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": value})
                res_valid = fx.run_audit("--offline", "--json")
                self.assertEqual(res_valid.returncode, 0, f"{label}: {res_valid.stdout}")
                base_valid = next(
                    c for c in json.loads(res_valid.stdout)["checks"] if c["id"] == "anthropic_base_url"
                )
                self.assertEqual(base_valid["status"], "pass", label)
                self.assertEqual(base_valid["details"]["domainCategory"], "official", label)
                self.assertNotIn("api.anthropic.com", json.dumps(base_valid), label)

            # 2c. Invalid ports, internal whitespace, backslashes, and control characters -> invalid, no leak
            secret_invalid_segment = "SECRET_INVALID_BASEURL_SEGMENT_555"
            invalid_urls = (
                "https://api.anthropic.com:notaport/v1",
                "https://api.anthropic.com:99999/v1",
                "https://api.anthropic.com:65536/v1",
                "https://api.anthropic.com:/v1",
                "https://api.anthropic.com:0/v1",
                "https://api.anthropic.com /v1",
                "https://api.anthropic.com\u3000/v1",
                "https://gateway.secret.example\\@api.anthropic.com/v1",
                "https://api.anthropic.com\n/v1",
                "https://api.anthropic.com\x00/v1",
                "https://api.anthropic.com/\x07v1",
                f"not a url {secret_invalid_segment}",
            )
            for url in invalid_urls:
                fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": url})
                res_bad_url = fx.run_audit("--offline", "--json")
                self.assertEqual(res_bad_url.returncode, 0, f"{url!r}: {res_bad_url.stdout}")
                base_bad_url = next(
                    c for c in json.loads(res_bad_url.stdout)["checks"] if c["id"] == "anthropic_base_url"
                )
                self.assertEqual(base_bad_url["status"], "warn", repr(url))
                self.assertEqual(base_bad_url["details"]["domainCategory"], "invalid", repr(url))
                self.assertIn("invalid or unsupported URL (value omitted)", base_bad_url["summary"])
                blob = json.dumps(base_bad_url) + base_bad_url["summary"]
                self.assertNotIn("api.anthropic.com", blob)
                self.assertNotIn("gateway.secret.example", blob)
            self.assertNotIn(secret_invalid_segment, res_bad_url.stdout + res_bad_url.stderr)

            # Non-string settings value -> invalid, value not echoed
            fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": True})
            res_nonstr_url = fx.run_audit("--offline", "--json")
            base_nonstr_url = next(
                c for c in json.loads(res_nonstr_url.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_nonstr_url["status"], "warn")
            self.assertEqual(base_nonstr_url["details"]["domainCategory"], "invalid")

            # 3. Third-party URL with credentials and path -> WARN, category only, zero URL/host/credential leak
            secret_user = "SECRET_BASEURL_USER_111"
            secret_pass = "SECRET_BASEURL_PASS_222"
            secret_host = "gateway.secret.example"
            secret_token = "SECRET_BASEURL_TOKEN_333"
            full_url = f"https://{secret_user}:{secret_pass}@{secret_host}/v1?token={secret_token}"
            fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": full_url})
            res_third = fx.run_audit("--offline", "--json")
            self.assertEqual(res_third.returncode, 0, res_third.stdout)
            base_third = next(c for c in json.loads(res_third.stdout)["checks"] if c["id"] == "anthropic_base_url")
            self.assertEqual(base_third["status"], "warn")
            self.assertEqual(base_third["details"]["domainCategory"], "third_party")
            self.assertFalse(base_third["details"]["fullUrlEmitted"])
            check_blob = json.dumps(base_third)
            for forbidden in (secret_user, secret_pass, secret_host, secret_token, full_url):
                self.assertNotIn(forbidden, check_blob)
                self.assertNotIn(forbidden, res_third.stdout + res_third.stderr)
            self.assertIn("full URL omitted", base_third["summary"])

            # 4. Loopback endpoint -> WARN, category loopback, hostname omitted
            fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": "http://127.0.0.1:8080/v1"})
            res_loopback = fx.run_audit("--offline", "--json")
            self.assertEqual(res_loopback.returncode, 0, res_loopback.stdout)
            base_loopback = next(
                c for c in json.loads(res_loopback.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_loopback["status"], "warn")
            self.assertEqual(base_loopback["details"]["domainCategory"], "loopback")
            self.assertNotIn("127.0.0.1", json.dumps(base_loopback))

            # 5. Invalid URL value -> WARN, raw value omitted
            secret_invalid = "SECRET_INVALID_BASEURL_444"
            fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": f"not a url {secret_invalid}"})
            res_invalid = fx.run_audit("--offline", "--json")
            self.assertEqual(res_invalid.returncode, 0, res_invalid.stdout)
            base_invalid = next(
                c for c in json.loads(res_invalid.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_invalid["status"], "warn")
            self.assertEqual(base_invalid["details"]["domainCategory"], "invalid")
            self.assertNotIn(secret_invalid, res_invalid.stdout + res_invalid.stderr)

            # 6. Shell environment ANTHROPIC_BASE_URL is also checked; hostname never echoed
            fx.write_settings()
            env_host = "env-gateway.secret.example"
            res_env = fx.run_audit(
                "--offline",
                "--json",
                extra_env={"ANTHROPIC_BASE_URL": f"https://{env_host}/v1"},
            )
            self.assertEqual(res_env.returncode, 0, res_env.stdout)
            base_env = next(c for c in json.loads(res_env.stdout)["checks"] if c["id"] == "anthropic_base_url")
            self.assertEqual(base_env["status"], "warn")
            self.assertEqual(base_env["details"]["domainCategory"], "third_party")
            self.assertEqual(base_env["details"]["categoriesBySource"], {"process_env": "third_party"})
            self.assertNotIn(env_host, json.dumps(base_env))

            # 7a. settings and shell conflict (settings official, shell third-party) -> WARN with both categories and precedence
            conflict_host = "conflict-gateway.secret.example"
            fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": "https://api.anthropic.com/v1"})
            res_conflict_a = fx.run_audit(
                "--offline",
                "--json",
                extra_env={"ANTHROPIC_BASE_URL": f"https://{conflict_host}/v1"},
            )
            self.assertEqual(res_conflict_a.returncode, 0, res_conflict_a.stdout)
            base_conflict_a = next(
                c for c in json.loads(res_conflict_a.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_conflict_a["status"], "warn")
            self.assertEqual(
                base_conflict_a["details"]["categoriesBySource"],
                {"settings_env": "official", "process_env": "third_party"},
            )
            self.assertEqual(base_conflict_a["details"]["effectiveSource"], "settings_env")
            self.assertEqual(base_conflict_a["details"]["effectiveCategory"], "official")
            self.assertTrue(base_conflict_a["details"]["sourcesDiffer"])
            self.assertIn("settings env is official", base_conflict_a["summary"])
            self.assertIn("shell environment is third-party", base_conflict_a["summary"])
            self.assertIn("settings env overrides shell exports for CLI sessions", base_conflict_a["summary"])
            self.assertIn("Claude Desktop launch environment takes precedence", base_conflict_a["summary"])
            self.assertIn("a non-official source is present", base_conflict_a["summary"])
            self.assertNotIn(conflict_host, res_conflict_a.stdout + res_conflict_a.stderr)

            # 7b. settings and shell conflict (settings third-party, shell official) -> WARN with both categories
            fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": f"https://{conflict_host}/v1"})
            res_conflict_b = fx.run_audit(
                "--offline",
                "--json",
                extra_env={"ANTHROPIC_BASE_URL": "https://api.anthropic.com/v1"},
            )
            self.assertEqual(res_conflict_b.returncode, 0, res_conflict_b.stdout)
            base_conflict_b = next(
                c for c in json.loads(res_conflict_b.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_conflict_b["status"], "warn")
            self.assertEqual(
                base_conflict_b["details"]["categoriesBySource"],
                {"settings_env": "third_party", "process_env": "official"},
            )
            self.assertEqual(base_conflict_b["details"]["effectiveSource"], "settings_env")
            self.assertEqual(base_conflict_b["details"]["effectiveCategory"], "third_party")
            self.assertTrue(base_conflict_b["details"]["sourcesDiffer"])
            self.assertIn("settings env is third-party", base_conflict_b["summary"])
            self.assertIn("shell environment is official", base_conflict_b["summary"])
            self.assertIn("settings env overrides shell exports for CLI sessions", base_conflict_b["summary"])
            self.assertIn("Claude Desktop launch environment takes precedence", base_conflict_b["summary"])
            self.assertNotIn(conflict_host, res_conflict_b.stdout + res_conflict_b.stderr)

            # 7c. settings explicit empty string cancels the shell export per official docs
            fx.write_settings(extra_env={"ANTHROPIC_BASE_URL": ""})
            res_empty_setting = fx.run_audit("--offline", "--json")
            base_empty_setting = next(
                c for c in json.loads(res_empty_setting.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_empty_setting["status"], "pass")
            self.assertEqual(base_empty_setting["details"]["effectiveCategory"], "unset")
            self.assertIn("explicitly empty in settings env", base_empty_setting["summary"])

            res_empty_with_official = fx.run_audit(
                "--offline",
                "--json",
                extra_env={"ANTHROPIC_BASE_URL": "https://api.anthropic.com/v1"},
            )
            base_empty_official = next(
                c for c in json.loads(res_empty_with_official.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_empty_official["status"], "pass")
            self.assertEqual(base_empty_official["details"]["effectiveCategory"], "unset")
            self.assertTrue(base_empty_official["details"]["sourcesDiffer"])
            self.assertTrue(base_empty_official["details"]["settingsEmptyCancelsShell"])
            self.assertIn("explicit empty string", base_empty_official["summary"])
            self.assertIn("cancels the shell export", base_empty_official["summary"])
            self.assertIn("shell environment is official", base_empty_official["summary"])
            self.assertIn("settings env overrides shell exports for CLI sessions", base_empty_official["summary"])

            res_empty_with_third = fx.run_audit(
                "--offline",
                "--json",
                extra_env={"ANTHROPIC_BASE_URL": f"https://{conflict_host}/v1"},
            )
            base_empty_third = next(
                c for c in json.loads(res_empty_with_third.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_empty_third["status"], "warn")
            self.assertEqual(base_empty_third["details"]["effectiveCategory"], "unset")
            self.assertEqual(base_empty_third["details"]["domainCategory"], "third_party")
            self.assertIn("cancels the shell export", base_empty_third["summary"])
            self.assertIn("a non-official source is present", base_empty_third["summary"])
            self.assertNotIn(conflict_host, res_empty_with_third.stdout + res_empty_with_third.stderr)

            # 7d. Missing settings file while shell ANTHROPIC_BASE_URL is set -> WARN (settings not verified)
            fx.settings_path.unlink()
            res_missing_shell = fx.run_audit(
                "--offline",
                "--json",
                extra_env={"ANTHROPIC_BASE_URL": "https://api.anthropic.com/v1"},
            )
            self.assertEqual(res_missing_shell.returncode, 1, res_missing_shell.stdout)
            base_missing_shell = next(
                c for c in json.loads(res_missing_shell.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_missing_shell["status"], "warn")
            self.assertTrue(base_missing_shell["details"]["settingsUnverified"])
            self.assertEqual(base_missing_shell["details"]["categoriesBySource"], {"process_env": "official"})
            self.assertIn("could not be read", base_missing_shell["summary"])
            self.assertIn("could not be verified", base_missing_shell["summary"])

            # 7e. Missing settings file and unset shell env -> WARN (cannot verify), settings check fails
            res_missing = fx.run_audit("--offline", "--json")
            self.assertEqual(res_missing.returncode, 1, res_missing.stdout)
            base_missing = next(
                c for c in json.loads(res_missing.stdout)["checks"] if c["id"] == "anthropic_base_url"
            )
            self.assertEqual(base_missing["status"], "warn")
            self.assertFalse(base_missing["details"]["settingsAvailable"])
            self.assertFalse(base_missing["details"]["configured"])

    def test_shadowrocket_iphone_companion_template(self):
        conf_path = TEMPLATES_DIR / "shadowrocket-iphone.conf"
        self.assertTrue(conf_path.is_file(), "Missing templates/shadowrocket-iphone.conf")
        text = conf_path.read_text(encoding="utf-8")

        # Hardened [General] settings
        for required_setting in (
            "ipv6 = false",
            "prefer-ipv6 = false",
            "dns-direct-system = false",
            "dns-direct-fallback-proxy = true",
            "hijack-dns = 8.8.8.8:53, 8.8.4.4:53",
            "udp-policy-not-supported-behaviour = REJECT",
            "block-quic = all-proxy",
            "bypass-system = true",
        ):
            self.assertIn(required_setting, text)

        # 🔒 Anthropic group must be fallback ending in REJECT and never contain DIRECT
        group_match = re.search(r"^🔒 Anthropic\s*=\s*(.+)$", text, re.MULTILINE)
        self.assertIsNotNone(group_match, "Missing 🔒 Anthropic proxy group")
        group_def = group_match.group(1)
        self.assertTrue(group_def.startswith("fallback,"), f"Expected fallback group, got: {group_def}")
        self.assertEqual(group_def.split(",")[:4], ["fallback", "YOUR_PRIMARY_US_NODE", "YOUR_BACKUP_US_NODE", "REJECT"])
        self.assertNotIn("DIRECT", group_def)

        # All core, verification, telemetry, Stripe, OAuth/FCM, and STUN rules pinned to 🔒 Anthropic
        for rule in (
            "DOMAIN-SUFFIX,anthropic.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,claude.ai,🔒 Anthropic",
            "DOMAIN-SUFFIX,claude.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,claudeusercontent.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,claudemcpclient.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,claudemcpcontent.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,challenges.cloudflare.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,arkoselabs.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,siftscience.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,hcaptcha.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,datadoghq.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,statsig.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,statsigapi.net,🔒 Anthropic",
            "DOMAIN-SUFFIX,growthbook.io,🔒 Anthropic",
            "DOMAIN-SUFFIX,intercom.io,🔒 Anthropic",
            "DOMAIN-SUFFIX,intercom.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,stripe.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,stripe.network,🔒 Anthropic",
            "DOMAIN-SUFFIX,stripecdn.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,accounts.google.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,waa-pa.clients6.google.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,fcmtoken.googleapis.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,firebaseinstallations.googleapis.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,firebaselogging.googleapis.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,iid.googleapis.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,device-provisioning.googleapis.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,crashlyticsreports-pa.googleapis.com,🔒 Anthropic",
            "DOMAIN-SUFFIX,net.coffee,🔒 Anthropic",
            "DST-PORT,3478,REJECT",
            "DST-PORT,19302,REJECT",
        ):
            self.assertIn(rule, text)

        # Non-Claude AI stays OFF 🔒 Anthropic; apple.com is never routed to 🔒 Anthropic
        self.assertIn("DOMAIN-SUFFIX,githubcopilot.com,Dev/Cloud", text)
        self.assertIn("DOMAIN-SUFFIX,grok.com,General", text)
        self.assertIn("DOMAIN-SUFFIX,x.ai,General", text)
        self.assertNotIn("DOMAIN-SUFFIX,apple.com,🔒 Anthropic", text)

        # Placeholder nodes present and zero personal emails or API keys
        self.assertIn("YOUR_PRIMARY_US_NODE", text)
        self.assertIn("YOUR_BACKUP_US_NODE", text)
        self.assertNotIn("sk-ant-", text)
        self.assertIsNone(
            re.search(r"[A-Za-z0-9._%+-]+@(?:gmail|163|qq|icloud|outlook)\.[A-Za-z]{2,}", text, re.IGNORECASE)
        )

    def test_lulu_pac_port_10000_and_claude_duet_presence_absence(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # 1. Missing 127.0.0.1:10000 allow on com.anthropic.claudefordesktop -> MUST FAIL
            missing_10000 = [
                s for s in default_valid_lulu_rule_specs(fx.root, fx.port, fx.pac_port)
                if not (s.get("signatureIdentifier") == "com.anthropic.claudefordesktop" and s.get("endpointPort") == str(fx.pac_port))
            ]
            fx.write_lulu_rules(missing_10000)
            res_missing = fx.run_audit("--offline", "--json")
            self.assertEqual(res_missing.returncode, 1)
            self.assertIn("missing 127.0.0.1:10000 PAC allow rule", res_missing.stdout)

            # 2. CLI identity com.anthropic.claude-code must NOT be given port 10000 allow -> MUST FAIL
            cli_with_10000 = default_valid_lulu_rule_specs(fx.root, fx.port, fx.pac_port) + [{
                "key": dev_id_key(CLI_PROXY_IDENTITY),
                "signatureIdentifier": CLI_PROXY_IDENTITY,
                "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                "endpointAddr": "127.0.0.1",
                "endpointPort": str(fx.pac_port),
                "action": "allow",
            }]
            fx.write_lulu_rules(cli_with_10000)
            res_cli_10000 = fx.run_audit("--offline", "--json")
            self.assertEqual(res_cli_10000.returncode, 1)
            self.assertIn("com.anthropic.claude-code has conflicting allow rule", res_cli_10000.stdout)

            # 3. Claude Duet.app absent -> PASS without com.anthropic.aibo.macOS rule
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port, fx.pac_port, include_duet=False))
            res_no_duet = fx.run_audit("--offline", "--json")
            self.assertEqual(res_no_duet.returncode, 0, res_no_duet.stdout)
            sw_check = next(c for c in json.loads(res_no_duet.stdout)["checks"] if c["id"] == "software")
            self.assertFalse(sw_check["details"]["claudeDuet"])

            # 4. Claude Duet.app present WITHOUT com.anthropic.aibo.macOS rule -> MUST FAIL
            (fx.apps_dir / "Claude Duet.app").mkdir()
            res_duet_missing_rule = fx.run_audit("--offline", "--json")
            self.assertEqual(res_duet_missing_rule.returncode, 1)
            self.assertIn("com.anthropic.aibo.macOS missing 127.0.0.1:17896 allow rule", res_duet_missing_rule.stdout)
            self.assertIn("com.anthropic.aibo.macOS missing 127.0.0.1:10000 PAC allow rule", res_duet_missing_rule.stdout)

            # 5. Claude Duet.app present WITH complete com.anthropic.aibo.macOS rules (17896 + 10000 + *:*) -> PASS
            fx.write_lulu_rules(default_valid_lulu_rule_specs(fx.root, fx.port, fx.pac_port, include_duet=True))
            res_duet_ok = fx.run_audit("--offline", "--json")
            self.assertEqual(res_duet_ok.returncode, 0, res_duet_ok.stdout)
            parsed = json.loads(res_duet_ok.stdout)
            lulu_check = next(c for c in parsed["checks"] if c["id"] == "lulu_rules")
            self.assertTrue(lulu_check["details"]["claudeDuetChecked"])

    def test_claude_desktop_main_log_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))

            # 1. Missing main.log -> skip
            res_skip = fx.run_audit("--offline", "--json")
            self.assertEqual(res_skip.returncode, 0)
            log_skip = next(c for c in json.loads(res_skip.stdout)["checks"] if c["id"] == "claude_desktop_log")
            self.assertEqual(log_skip["status"], "skip")

            # 2. Healthy proxied bootPreconnect + 0 ERR_INVALID_HANDLE -> pass
            fx.claude_log_path.write_text(
                "2026-12-21 10:00:00 [info] [bootPreconnect] proxy for https://claude.ai resolved in 4 ms (proxied)\n",
                encoding="utf-8",
            )
            res_ok = fx.run_audit("--offline", "--json")
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout)
            log_ok = next(c for c in json.loads(res_ok.stdout)["checks"] if c["id"] == "claude_desktop_log")
            self.assertEqual(log_ok["status"], "pass")
            self.assertEqual(log_ok["details"]["latestBootPreconnectMode"], "proxied")
            self.assertEqual(log_ok["details"]["errInvalidHandleCount"], 0)

            # 3. Historical ERR_INVALID_HANDLE recovered to latest (proxied) -> warn (overall still pass)
            fx.claude_log_path.write_text(
                "2026-12-21 09:00:00 [error] net::ERR_INVALID_HANDLE (errorCode: -5)\n"
                "2026-12-21 10:05:00 [info] [bootPreconnect] proxy for https://claude.ai resolved in 3 ms (proxied)\n",
                encoding="utf-8",
            )
            res_warn = fx.run_audit("--offline", "--json")
            self.assertEqual(res_warn.returncode, 0, res_warn.stdout)
            log_warn = next(c for c in json.loads(res_warn.stdout)["checks"] if c["id"] == "claude_desktop_log")
            self.assertEqual(log_warn["status"], "warn")
            self.assertEqual(log_warn["details"]["latestBootPreconnectMode"], "proxied")
            self.assertEqual(log_warn["details"]["errInvalidHandleCount"], 1)

            # 4. Latest (direct) + ERR_INVALID_HANDLE -> fail (and never echoes secret token in log line)
            secret_marker = "SECRET_LOG_QUERY_TOKEN_4422"
            fx.claude_log_path.write_text(
                f"2026-12-21 10:10:00 [info] [bootPreconnect] proxy for https://claude.ai/?t={secret_marker} resolved in 2 ms (direct)\n"
                "2026-12-21 10:10:01 [error] net::ERR_INVALID_HANDLE (errorCode: -5)\n",
                encoding="utf-8",
            )
            res_fail = fx.run_audit("--offline", "--json")
            self.assertEqual(res_fail.returncode, 1)
            self.assertNotIn(secret_marker, res_fail.stdout + res_fail.stderr)
            log_fail = next(c for c in json.loads(res_fail.stdout)["checks"] if c["id"] == "claude_desktop_log")
            self.assertEqual(log_fail["status"], "fail")
            self.assertEqual(log_fail["details"]["latestBootPreconnectMode"], "direct")
            self.assertEqual(log_fail["details"]["errInvalidHandleCount"], 1)

    def test_no_untested_client_recommendations_in_skill_and_docs(self):
        forbidden_client = re.compile("clash" + r"[\s_-]*" + "verge", re.IGNORECASE)
        stale_name = re.compile("claude-" + "egress-shield|audit_claude_" + r"egress\.sh")
        public_paths = list(SKILL_ROOT.rglob("*")) + [
            REPO_ROOT / "README.md",
            REPO_ROOT / "README.zh.md",
        ]
        for path in public_paths:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertIsNone(
                forbidden_client.search(text),
                f"Unexpected untested client reference in {path.relative_to(REPO_ROOT)}",
            )
            self.assertIsNone(
                stale_name.search(text),
                f"Stale pre-rebrand identifier in public file {path.relative_to(REPO_ROOT)}",
            )

    @staticmethod
    def pac_domains():
        pac = (TEMPLATES_DIR / "clash-party.pac").read_text(encoding="utf-8")
        domain_list = re.search(r"var CLAUDE_FAIL_CLOSED_DOMAINS = \[([^]]+)\]", pac)[1]
        return re.findall(r'"([^"]+)"', domain_list)

    def test_matcher_parity_across_js_yaml_and_flclash_relay(self):
        """JS template, YAML template, and flclash-relay.js must share the same Claude matchers with UDP reject first."""
        js_path = TEMPLATES_DIR / "clash-party-override.js"
        yaml_path = TEMPLATES_DIR / "clash-party-override.yaml"
        relay_path = SKILL_ROOT / "flclash" / "flclash-relay.js"

        # 1. JS template matchers
        js_code = f"""
const {{ main }} = require({json.dumps(str(js_path))});
const out = main(
  {{ proxies: [{{ name: 'NodeA' }}, {{ name: 'NodeB' }}], rules: ['MATCH,NodeA'] }},
  {{ group: 'Claude-Shield', proxies: ['NodeA', 'NodeB'] }}
);
process.stdout.write(JSON.stringify(out.rules.slice(0, -1)));
"""
        js_rules = json.loads(subprocess.run(["node", "-e", js_code], capture_output=True, text=True, check=True).stdout)

        # 2. YAML template matchers
        yaml_rules = []
        in_rules = False
        for line in yaml_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("+"):
                in_rules = stripped == "+rules:"
                continue
            if in_rules and stripped.startswith("- "):
                yaml_rules.append(stripped[2:].strip().replace("<YOUR_CLAUDE_FAIL_CLOSED_GROUP>", "Claude-Shield"))

        # 3. Pure flclash-relay.js main() output on synthetic config
        relay_code = f"""
const {{ main }} = require({json.dumps(str(relay_path))});
const out = main({{ proxies: [{{ name: 'Daily' }}], 'proxy-groups': [], rules: ['MATCH,Daily'] }});
process.stdout.write(JSON.stringify(out.rules.slice(0, -1)));
"""
        relay_rules = json.loads(subprocess.run(["node", "-e", relay_code], capture_output=True, text=True, check=True).stdout)

        def split_rules(rules, target_suffix):
            udp_matchers = []
            route_matchers = []
            first_route = None
            for idx, r in enumerate(rules):
                if r.startswith("AND,((NETWORK,UDP),(") and r.endswith(")),REJECT"):
                    m = r[len("AND,((NETWORK,UDP),("):-len(")),REJECT")]
                    udp_matchers.append(m)
                    if first_route is not None:
                        self.fail(f"UDP reject rule after routing rule: {r}")
                elif r.endswith(target_suffix):
                    if first_route is None:
                        first_route = idx
                    route_matchers.append(r[:-len(target_suffix)])
                elif r.endswith(target_suffix + ",no-resolve"):
                    if first_route is None:
                        first_route = idx
                    route_matchers.append(r[:-len(target_suffix + ",no-resolve")] + ",no-resolve")
                elif not (r.endswith(",DIRECT,no-resolve") or r in ("DST-PORT,3478,REJECT", "DST-PORT,19302,REJECT")):
                    self.fail(f"Unexpected rule: {r}")
            return udp_matchers, route_matchers

        js_udp, js_route = split_rules(js_rules, ",Claude-Shield")
        yaml_udp, yaml_route = split_rules(yaml_rules, ",Claude-Shield")
        relay_udp, relay_route = split_rules(relay_rules, ",claude-relay")

        self.assertEqual(js_udp, yaml_udp)
        self.assertEqual(js_route, yaml_route)

        expected_cidrs = [
            "IP-CIDR,160.79.104.0/23,no-resolve",
            "IP-CIDR,153.61.224.0/22,no-resolve",
            "IP-CIDR6,2607:6bc0::/48,no-resolve",
        ]
        self.assertEqual(relay_udp, js_route + expected_cidrs)
        self.assertEqual(relay_route, js_route + expected_cidrs)

        shared = set(self.pac_domains())
        self.assertEqual(len(shared), 26)
        self.assertEqual({r.split(",")[1] for r in js_route if r.startswith("DOMAIN-SUFFIX,")}, shared)
        mobile = (TEMPLATES_DIR / "shadowrocket-iphone.conf").read_text(encoding="utf-8").split("[Rule]")[1]
        mobile_rules = [r for r in mobile.splitlines() if r and not r.startswith("#")]
        self.assertEqual(
            {r.split(",")[1] for r in mobile_rules if r.endswith(",🔒 Anthropic")},
            shared | {"stripe.com", "stripe.network", "stripecdn.com"},
        )
        local_v4 = ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16")
        for rules in (js_rules, yaml_rules, relay_rules, mobile_rules):
            for port in (3478, 19302):
                reject_index = rules.index(f"DST-PORT,{port},REJECT")
                for prefix in local_v4:
                    self.assertLess(rules.index(f"IP-CIDR,{prefix},DIRECT,no-resolve"), reject_index)
            self.assertFalse(any(r.endswith(",DIRECT") and r.startswith("DOMAIN-SUFFIX,") for r in rules))

    def test_flclash_desktop_path_selects_pac_and_lulu_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            (fx.apps_dir / "FlClash.app").mkdir()
            self.set_flclash_pac(fx)

            def audit(*args):
                res = fx.run_audit("--client", "flclash", "--json", *args)
                return res.returncode, {c["id"]: c for c in json.loads(res.stdout)["checks"]}

            self.assertEqual(fx.run_audit("--desktop-path", "bogus", "--offline").returncode, 2)
            # Strict LuLu rules break the TUN path, but the PAC path needs them.
            fx.set_scutil_pac(enabled=False)
            code, checks = audit()
            self.assertEqual((code, checks["lulu_rules"]["status"], checks["pac"]["status"]), (1, "fail", "skip"))
            fx.set_scutil_pac(enabled=True)
            code, checks = audit("--desktop-path", "pac", "--pac-url", "http://127.0.0.1:10000/pac")
            self.assertEqual((code, checks["lulu_rules"]["status"], checks["pac"]["status"]), (3, "pass", "pass"))
            self.assertEqual(checks["flclash_runtime"]["details"]["desktopPath"], "pac")

            # The installed PAC service selects the PAC path, and an explicit option wins.
            self.set_flclash_pac_agent(fx)
            code, checks = audit()
            self.assertEqual((code, checks["pac"]["status"]), (3, "pass"))
            self.assertTrue(checks["pac"]["details"]["systemPacUrlMatches"])
            self.assertEqual(audit("--desktop-path", "tun")[0], 1)

            # FlClash's own System Proxy switch replaces the PAC setting.
            fx.set_scutil_pac(enabled=False)
            self.assertEqual(audit()[1]["pac"]["status"], "fail")
            fx.set_scutil_pac(enabled=True)
            # The PAC path is not fail-closed without the LuLu rules.
            fx.write_lulu_rules([])
            self.assertEqual(audit()[1]["lulu_rules"]["status"], "fail")

    def set_flclash_pac(self, fx, mixed_port=7890):
        template = (TEMPLATES_DIR / "clash-party.pac").read_text(encoding="utf-8")
        body = template.replace("%mixed-port%", str(mixed_port))
        fx.set_scutil_pac()
        fx.set_curl_ok(body)
        return body

    def set_flclash_pac_agent(self, fx):
        plist = fx.flclash_pac_plist_path
        plist.parent.mkdir(exist_ok=True)
        plist.write_bytes(plistlib.dumps({
            "Label": "local.claude-egress.pac",
            "ProgramArguments": ["/usr/bin/python3", str(Path.home() / ".config/claude-egress/pac_server.py")],
        }))
        launchctl = fx.bin_dir / "launchctl"
        state = f"\tpath = {plist}\n\tstate = running\n\tpid = 123\n"
        make_executable(launchctl, "#!/usr/bin/env python3\nprint(" + repr(state) + ")\n")
        return launchctl

    def get_flclash_pac_check(self, fx, *args):
        result = fx.run_audit("--client", "flclash", "--json", *args)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["schemaVersion"], 1)
        return next(c for c in payload["checks"] if c["id"] == "pac")

    def test_flclash_pac_requires_http_200_and_valid_utf8(self):
        response = (200, b"")

        class PacHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                status, body = response
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # curl closes the connection when Content-Length exceeds the limit.

            def log_message(self, *_args):
                pass

        with tempfile.TemporaryDirectory() as tmp, http.server.HTTPServer(("127.0.0.1", 0), PacHandler) as server:
            fx = AuditFixtureEnv(Path(tmp), pac_port=server.server_port)
            (fx.apps_dir / "FlClash.app").mkdir()
            body = self.set_flclash_pac(fx).encode("utf-8")
            url = f"http://127.0.0.1:{server.server_port}/pac"
            real_curl = shutil.which("curl")
            self.assertIsNotNone(real_curl, "curl is needed for the local HTTP PAC fixture")
            probes = fx.curl_stub.with_name("curl-probes")
            fx.curl_stub.rename(probes)
            make_executable(fx.curl_stub, f"""#!/bin/sh
for url; do :; done
if [ "$url" = {shlex.quote(url)} ]; then exec {shlex.quote(real_curl)} "$@"; fi
exec {shlex.quote(str(probes))} "$@"
""")

            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                for label, status, content, expected, error in (
                    ("ok", 200, body, "pass", None),
                    ("redirect", 302, body, "fail", None),
                    ("not_found", 404, body, "fail", None),
                    ("server_error", 500, body, "fail", None),
                    ("invalid_utf8", 200, body + b"\xff", "fail", "invalid_utf8"),
                    ("binary_pac", 200, body + b"\0", "fail", "binary_pac"),
                    ("oversized", 200, body + b" " * (1024 * 1024), "fail", None),
                ):
                    with self.subTest(label=label):
                        response = (status, content)
                        pac = self.get_flclash_pac_check(fx, "--desktop-path", "pac", "--pac-url", url)
                        self.assertEqual(pac["status"], expected)
                        self.assertEqual(pac["details"]["pacFetched"], expected == "pass")
                        if status != 200:
                            self.assertEqual(pac["details"]["fetchHttpStatus"], status)
                        if error:
                            self.assertEqual(pac["details"]["pacError"], error)
                        if label == "oversized":
                            self.assertIn("exceeds the size limit", pac["summary"])
            finally:
                server.shutdown()
                worker.join()

    def test_pac_file_rejects_invalid_utf8_with_json_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            path = fx.root / "invalid.pac"
            path.write_bytes(b"\xff")
            result = fx.run_audit("--offline", "--pac-file", str(path), "--json")
            self.assertEqual(result.returncode, 1, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["schemaVersion"], 1)
            pac = next(c for c in payload["checks"] if c["id"] == "pac")
            self.assertEqual(pac["status"], "fail")
            self.assertEqual(pac["details"]["pacError"], "invalid_utf8")

    def test_flclash_auto_detects_active_local_pac_with_missing_plist(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            (fx.apps_dir / "FlClash.app").mkdir()
            self.assertFalse(fx.flclash_pac_plist_path.exists())
            for url in ("http://127.0.0.1:10000/pac", "http://localhost:10000/claude.pac"):
                with self.subTest(url=url):
                    fx.set_scutil_pac(pac_url=url)
                    result = fx.run_audit("--client", "flclash", "--desktop-path", "auto", "--json")
                    self.assertEqual(result.returncode, 1, result.stderr)
                    payload = json.loads(result.stdout)
                    self.assertEqual(payload["schemaVersion"], 1)
                    checks = {c["id"]: c for c in payload["checks"]}
                    self.assertEqual(checks["pac"]["status"], "fail")
                    self.assertEqual(checks["flclash_runtime"]["details"]["desktopPath"], "pac")
                    self.assertIn("plist is missing", checks["pac"]["summary"])
            self.assertEqual(self.get_flclash_pac_check(fx, "--desktop-path", "tun")["status"], "skip")

    def test_flclash_pac_system_state_must_be_verifiable(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            (fx.apps_dir / "FlClash.app").mkdir()
            self.set_flclash_pac(fx)
            self.set_flclash_pac_agent(fx)
            for output in ("exit 1", "exit 0", "echo 'proxy : incomplete'"):
                with self.subTest(scutil=output):
                    make_executable(fx.scutil_stub, f"#!/bin/sh\n{output}\n")
                    pac = self.get_flclash_pac_check(fx)
                    self.assertEqual(pac["status"], "unverified")
                    self.assertFalse(pac["details"]["systemPacChecked"])
                    self.assertTrue(pac["details"]["pacSyntaxEvaluated"])

    def test_flclash_pac_rejects_broken_javascript_and_wrong_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            (fx.apps_dir / "FlClash.app").mkdir()
            body = self.set_flclash_pac(fx)
            self.set_flclash_pac_agent(fx)
            broken_pacs = {
                "syntax": body + "\nvar broken = ;",
                "protected-direct": body.replace("return CLAUDE_PROXY;", 'return "DIRECT";'),
                "protected-wrong-port": body.replace("return CLAUDE_PROXY;", 'return "PROXY 127.0.0.1:7890";'),
                "protected-direct-fallback": body.replace("return CLAUDE_PROXY;", 'return CLAUDE_PROXY + "; DIRECT";'),
                "loopback-proxied": body.replace('return "DIRECT";', "return DEFAULT_PROXY;"),
                "public-dedicated": body.replace("return DEFAULT_PROXY;", 'return "DIRECT; " + CLAUDE_PROXY;'),
                "public-empty": body.replace("return DEFAULT_PROXY;", 'return "";'),
                "public-malformed": body.replace("return DEFAULT_PROXY;", 'return "PROXY 127.0.0.1:65536";'),
            }
            for problem, broken in broken_pacs.items():
                with self.subTest(problem=problem):
                    fx.set_curl_ok(broken)
                    pac = self.get_flclash_pac_check(fx)
                    self.assertEqual(pac["status"], "fail")
                    self.assertTrue(pac["details"]["systemPacChecked"])
                    self.assertTrue(pac["details"]["pacSyntaxEvaluated"])
                    self.assertFalse(pac["details"]["pacRoutesMatch"])

    def test_flclash_pac_accepts_public_direct_or_mixed_proxy(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            (fx.apps_dir / "FlClash.app").mkdir()
            body = self.set_flclash_pac(fx, mixed_port=7893)
            self.set_flclash_pac_agent(fx)
            for route in ("DEFAULT_PROXY", '"DIRECT"', '"SOCKS5 localhost:7893"'):
                with self.subTest(route=route):
                    fx.set_curl_ok(body.replace("return DEFAULT_PROXY;", f"return {route};"))
                    pac = self.get_flclash_pac_check(fx)
                    self.assertEqual(pac["status"], "pass")
                    self.assertTrue(pac["details"]["systemPacUrlMatches"])
                    self.assertTrue(pac["details"]["pacRoutesMatch"])

    def test_flclash_pac_without_node_is_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            (fx.apps_dir / "FlClash.app").mkdir()
            self.set_flclash_pac(fx)
            self.set_flclash_pac_agent(fx)
            for name in ("bash", "sh", "python3", "awk", "cat"):
                (fx.bin_dir / name).symlink_to(shutil.which(name))
            result = fx.run_audit("--client", "flclash", "--json", extra_env={"PATH": str(fx.bin_dir)})
            pac = next(c for c in json.loads(result.stdout)["checks"] if c["id"] == "pac")
            self.assertEqual(pac["status"], "unverified")
            self.assertTrue(pac["details"]["systemPacChecked"])
            self.assertFalse(pac["details"]["pacSyntaxEvaluated"])

    def test_flclash_auto_flags_malformed_or_symlinked_pac_plist(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            (fx.apps_dir / "FlClash.app").mkdir()
            self.set_flclash_pac(fx)
            plist = fx.flclash_pac_plist_path
            plist.parent.mkdir()
            plist.write_text('<?xml version="1.0"?><plist><dict>')
            self.assertEqual(self.get_flclash_pac_check(fx)["status"], "fail")
            plist.unlink()
            plist.symlink_to(plist.with_name("missing.plist"))
            self.assertEqual(self.get_flclash_pac_check(fx)["status"], "fail")

    def test_flclash_managed_agent_absence_and_unknown_gui_domain(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = AuditFixtureEnv(Path(tmp))
            (fx.apps_dir / "FlClash.app").mkdir()
            self.set_flclash_pac(fx)
            self.assertEqual(self.get_flclash_pac_check(fx, "--desktop-path", "pac")["status"], "fail")
            launchctl = self.set_flclash_pac_agent(fx)
            for gui_status, expected in ((0, "fail"), (113, "unverified")):
                with self.subTest(gui_status=gui_status):
                    make_executable(launchctl, f"""#!/bin/sh
case "$2" in
  */local.claude-egress.pac) exit 113 ;;
  *) echo synthetic-gui-domain; exit {gui_status} ;;
esac
""")
                    pac = self.get_flclash_pac_check(fx)
                    self.assertEqual(pac["status"], expected)
                    self.assertEqual(pac["details"]["pacLaunchAgentChecked"], gui_status == 0)

    def test_client_selection_and_flclash_audit_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fx = AuditFixtureEnv(base)

            def checks_by_id(res):
                data = json.loads(res.stdout)
                return data, {c["id"]: c for c in data["checks"]}

            # 1. Invalid --client exits 2
            self.assertEqual(fx.run_audit("--client", "bogus", "--offline", "--json").returncode, 2)

            # 2. Both apps installed, no core plist -> auto selects clash-party
            (fx.apps_dir / "FlClash.app").mkdir()
            data, cmap = checks_by_id(fx.run_audit("--offline", "--json"))
            self.assertEqual((data["client"], data["clientReason"]), ("clash-party", "clash_party_app_present"))
            self.assertEqual(cmap["software"]["status"], "pass")
            self.assertNotIn("flclash_runtime", cmap)

            # 3. Core plist present (even alongside Clash Party.app) -> auto selects flclash
            fx.flclash_core_plist_path.parent.mkdir(parents=True, exist_ok=True)
            fx.flclash_core_plist_path.write_text("stub", encoding="utf-8")
            fx.set_scutil_pac(enabled=False)
            res_strict_lulu = fx.run_audit("--offline", "--json")
            data, cmap = checks_by_id(res_strict_lulu)
            self.assertEqual((data["client"], data["clientReason"]), ("flclash", "flclash_core_plist_present"))
            self.assertEqual(cmap["pac"]["status"], "skip")
            self.assertEqual(cmap["flclash_runtime"]["status"], "unverified")
            # Default fixture has strict Clash Party Desktop *:* block rules -> MUST fail for FlClash!
            self.assertEqual(cmap["lulu_rules"]["status"], "fail")
            self.assertEqual(res_strict_lulu.returncode, 1)

            # 4. Explicit --client clash-party overrides core plist
            data, cmap = checks_by_id(fx.run_audit("--client", "clash-party", "--offline", "--json"))
            self.assertEqual((data["client"], data["clientReason"]), ("clash-party", "explicit_flag"))
            self.assertNotIn("flclash_runtime", cmap)

            # 5. FlClash only + no LuLu -> software passes, LuLu skips, PAC skips, overall UNVERIFIED (exit 3)
            fx.flclash_core_plist_path.unlink()
            import shutil as _shutil
            _shutil.rmtree(fx.apps_dir / "Clash Party.app")
            _shutil.rmtree(fx.apps_dir / "LuLu.app")
            res_fl = fx.run_audit(
                "--offline", "--json",
                lulu_plist_override=fx.root / "no-lulu.plist",
                lulu_rules_override=fx.root / "no-rules.plist",
            )
            data, cmap = checks_by_id(res_fl)
            self.assertEqual((data["client"], data["clientReason"]), ("flclash", "flclash_app_present"))
            self.assertEqual(cmap["software"]["status"], "pass")
            self.assertEqual(cmap["lulu_preferences"]["status"], "skip")
            self.assertEqual(cmap["lulu_rules"]["status"], "skip")
            self.assertEqual(cmap["pac"]["status"], "skip")
            self.assertEqual(cmap["flclash_runtime"]["status"], "unverified")
            self.assertEqual(data["overall"], "unverified")
            self.assertEqual(res_fl.returncode, 3)

            # 6. FlClash + LuLu installed with disabled=True -> lulu_rules skips, overall UNVERIFIED (exit 3)
            (fx.apps_dir / "LuLu.app").mkdir()
            fx.write_lulu_plist(disabled=True)
            res_dis = fx.run_audit("--client", "flclash", "--offline", "--json")
            data, cmap = checks_by_id(res_dis)
            self.assertEqual(cmap["lulu_preferences"]["status"], "pass")
            self.assertEqual(cmap["lulu_rules"]["status"], "skip")
            self.assertEqual(data["overall"], "unverified")
            self.assertEqual(res_dis.returncode, 3)

            # 7. FlClash + LuLu enabled with non-blocking rules (no Desktop *:* block) -> lulu_rules passes, overall UNVERIFIED
            fx.write_lulu_plist(disabled=False)
            fx.write_lulu_rules([{
                "key": dev_id_key("ShipIt"),
                "signatureIdentifier": "ShipIt",
                "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                "endpointAddr": "*",
                "endpointPort": "*",
                "action": "block",
            }])
            res_ok = fx.run_audit("--client", "flclash", "--offline", "--json")
            data, cmap = checks_by_id(res_ok)
            self.assertEqual(cmap["lulu_rules"]["status"], "pass")
            self.assertEqual(data["overall"], "unverified")
            self.assertEqual(res_ok.returncode, 3)

            # 8. FlClash + LuLu enabled with unreadable rules -> lulu_rules unverified
            if hasattr(os, "geteuid") and os.geteuid() != 0:
                fx.lulu_rules_path.chmod(0)
                try:
                    res_unr = fx.run_audit("--client", "flclash", "--offline", "--json")
                    _, cmap = checks_by_id(res_unr)
                    self.assertEqual(cmap["lulu_rules"]["status"], "unverified")
                    self.assertEqual(res_unr.returncode, 3)
                finally:
                    fx.lulu_rules_path.chmod(0o600)

            # 8b. FlClash + LuLu IPv4+IPv6 full-range block -> fail
            fx.write_lulu_rules([
                {
                    "key": dev_id_key("com.anthropic.claudefordesktop"),
                    "signatureIdentifier": "com.anthropic.claudefordesktop",
                    "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                    "endpointAddr": "0.0.0.0/0",
                    "endpointPort": "*",
                    "action": "block",
                },
                {
                    "key": dev_id_key("com.anthropic.claudefordesktop"),
                    "signatureIdentifier": "com.anthropic.claudefordesktop",
                    "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                    "endpointAddr": "::/0",
                    "endpointPort": "*",
                    "action": "block",
                },
            ])
            res_cidr = fx.run_audit("--client", "flclash", "--offline", "--json")
            _, cmap = checks_by_id(res_cidr)
            self.assertEqual(cmap["lulu_rules"]["status"], "fail")
            self.assertEqual(res_cidr.returncode, 1)

            # 8c. FlClash + LuLu *:443 block alone -> unverified (must not pass)
            fx.write_lulu_rules([{
                "key": dev_id_key("com.anthropic.claudefordesktop"),
                "signatureIdentifier": "com.anthropic.claudefordesktop",
                "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                "endpointAddr": "*",
                "endpointPort": "443",
                "action": "block",
            }])
            res_443 = fx.run_audit("--client", "flclash", "--offline", "--json")
            _, cmap = checks_by_id(res_443)
            self.assertEqual(cmap["lulu_rules"]["status"], "unverified")
            self.assertEqual(res_443.returncode, 3)

            # 8d. FlClash + LuLu *:* block + *:443 allow -> unverified (specific port wins in LuLu)
            fx.write_lulu_rules([
                {
                    "key": dev_id_key("com.anthropic.claudefordesktop"),
                    "signatureIdentifier": "com.anthropic.claudefordesktop",
                    "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                    "endpointAddr": "*",
                    "endpointPort": "*",
                    "action": "block",
                },
                {
                    "key": dev_id_key("com.anthropic.claudefordesktop"),
                    "signatureIdentifier": "com.anthropic.claudefordesktop",
                    "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                    "endpointAddr": "*",
                    "endpointPort": "443",
                    "action": "allow",
                },
            ])
            res_mix = fx.run_audit("--client", "flclash", "--offline", "--json")
            _, cmap = checks_by_id(res_mix)
            self.assertEqual(cmap["lulu_rules"]["status"], "unverified")
            self.assertEqual(res_mix.returncode, 3)

            # 8e. FlClash + unrecognized LuLu bucket shape -> unverified (must not pass)
            bad_archive = {
                "$version": 100000,
                "$archiver": "NSKeyedArchiver",
                "$top": {"root": plistlib.UID(1)},
                "$objects": [
                    "$null",
                    {"$class": plistlib.UID(2), "NS.keys": [plistlib.UID(3)], "NS.objects": [plistlib.UID(4)]},
                    {"$classname": "NSMutableDictionary", "$classes": ["NSMutableDictionary", "NSDictionary", "NSObject"]},
                    "weirdBucket",
                    "unexpected-string-value",
                ],
            }
            with open(fx.lulu_rules_path, "wb") as fh:
                plistlib.dump(bad_archive, fh, fmt=plistlib.FMT_BINARY)
            res_bucket = fx.run_audit("--client", "flclash", "--offline", "--json")
            _, cmap = checks_by_id(res_bucket)
            self.assertEqual(cmap["lulu_rules"]["status"], "unverified")
            self.assertEqual(res_bucket.returncode, 3)

            # 8e-2. FlClash + Desktop dual-stack block + global *:443 Allow -> unverified (cross-bucket override)
            fx.write_lulu_rules([
                {
                    "key": dev_id_key("com.anthropic.claudefordesktop"),
                    "signatureIdentifier": "com.anthropic.claudefordesktop",
                    "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                    "endpointAddr": "0.0.0.0/0",
                    "endpointPort": "*",
                    "action": "block",
                },
                {
                    "key": dev_id_key("com.anthropic.claudefordesktop"),
                    "signatureIdentifier": "com.anthropic.claudefordesktop",
                    "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                    "endpointAddr": "::/0",
                    "endpointPort": "*",
                    "action": "block",
                },
                {
                    "key": "*",
                    "endpointAddr": "*",
                    "endpointPort": "443",
                    "action": "allow",
                    "scope": "global",
                },
            ])
            res_global_allow = fx.run_audit("--client", "flclash", "--offline", "--json")
            _, cmap = checks_by_id(res_global_allow)
            self.assertEqual(cmap["lulu_rules"]["status"], "unverified")
            self.assertEqual(res_global_allow.returncode, 3)

            # 8e-3. FlClash + global *:* Block alone -> unverified (may block Desktop under TUN)
            fx.write_lulu_rules([
                {
                    "key": "*",
                    "endpointAddr": "*",
                    "endpointPort": "*",
                    "action": "block",
                    "scope": "global",
                },
            ])
            res_global_block = fx.run_audit("--client", "flclash", "--offline", "--json")
            _, cmap = checks_by_id(res_global_block)
            self.assertEqual(cmap["lulu_rules"]["status"], "unverified")
            self.assertEqual(res_global_block.returncode, 3)

            # 8e-4. FlClash + valid bucket with unknown action / non-dict rule entry -> unverified
            bad_entry_archive = {
                "$version": 100000,
                "$archiver": "NSKeyedArchiver",
                "$top": {"root": plistlib.UID(1)},
                "$objects": [
                    "$null",
                    {"$class": plistlib.UID(2), "NS.keys": [plistlib.UID(3)], "NS.objects": [plistlib.UID(4)]},
                    {"$classname": "NSMutableDictionary", "$classes": ["NSMutableDictionary", "NSDictionary", "NSObject"]},
                    "com.anthropic.claudefordesktop",
                    {"$class": plistlib.UID(2), "NS.keys": [plistlib.UID(5)], "NS.objects": [plistlib.UID(6)]},
                    "rules",
                    {"$class": plistlib.UID(7), "NS.objects": [plistlib.UID(8), plistlib.UID(9)]},
                    {"$classname": "NSMutableArray", "$classes": ["NSMutableArray", "NSArray", "NSObject"]},
                    {"$class": plistlib.UID(2), "NS.keys": [plistlib.UID(10)], "NS.objects": [plistlib.UID(11)]},
                    "not-a-dict",
                    "action",
                    999,
                ],
            }
            with open(fx.lulu_rules_path, "wb") as fh:
                plistlib.dump(bad_entry_archive, fh, fmt=plistlib.FMT_BINARY)
            res_bad_entry = fx.run_audit("--client", "flclash", "--offline", "--json")
            _, cmap = checks_by_id(res_bad_entry)
            self.assertEqual(cmap["lulu_rules"]["status"], "unverified")
            self.assertEqual(res_bad_entry.returncode, 3)

            # 8f. FlClash + main.log bootPreconnect (direct) -> observation only (not PAC fail)
            fx.write_lulu_rules([{
                "key": dev_id_key("ShipIt"),
                "signatureIdentifier": "ShipIt",
                "signatureAuthorities": [ANTHROPIC_LEAF_AUTHORITY],
                "endpointAddr": "*",
                "endpointPort": "*",
                "action": "block",
            }])
            fx.claude_log_path.write_text("[bootPreconnect] proxy for https://claude.ai resolved in 1 ms (direct)\n", encoding="utf-8")
            res_log = fx.run_audit("--client", "flclash", "--offline", "--json")
            _, cmap = checks_by_id(res_log)
            self.assertEqual(cmap["claude_desktop_log"]["status"], "pass")
            self.assertTrue(cmap["claude_desktop_log"]["details"].get("observationOnly"))
            self.assertEqual(res_log.returncode, 3)

            # 8g. Orphaned core plist without FlClash.app -> software reports conflict
            fx.flclash_core_plist_path.parent.mkdir(parents=True, exist_ok=True)
            fx.flclash_core_plist_path.write_text("stub", encoding="utf-8")
            _shutil.rmtree(fx.apps_dir / "FlClash.app")
            res_orphan = fx.run_audit("--offline", "--json")
            data, cmap = checks_by_id(res_orphan)
            self.assertEqual(data["client"], "flclash")
            self.assertEqual(cmap["software"]["status"], "fail")
            self.assertTrue(cmap["software"]["details"].get("orphanedFlclashCorePlist"))
            self.assertIn("orphaned", cmap["software"]["summary"])
            fx.flclash_core_plist_path.unlink()

            # 9. Neither Clash Party nor FlClash installed -> software fails listing both
            res_none = fx.run_audit("--offline", "--json")
            data, cmap = checks_by_id(res_none)
            self.assertEqual(data["client"], "unknown")
            self.assertEqual(cmap["software"]["status"], "fail")
            self.assertIn("Clash Party", cmap["software"]["summary"])
            self.assertIn("FlClash", cmap["software"]["summary"])
            self.assertEqual(res_none.returncode, 1)

    def test_social_preview_png_dimensions(self):
        png_path = REPO_ROOT / ".github" / "social-preview.png"
        self.assertTrue(png_path.is_file(), "Missing .github/social-preview.png")
        header = png_path.read_bytes()[:24]
        self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n", "Not a valid PNG signature")
        width, height = struct.unpack(">II", header[16:24])
        self.assertEqual((width, height), (1280, 640), f"Expected 1280x640, got {width}x{height}")

    def test_flagship_visual_assets_present_and_non_empty(self):
        assets_dir = REPO_ROOT / ".github" / "assets"
        svg_names = (
            "hero-dark.svg",
            "hero-light.svg",
            "architecture-dark.svg",
            "architecture-light.svg",
            "claude-family-dark.svg",
            "claude-family-light.svg",
            "before-after-pac-dark.svg",
            "before-after-pac-light.svg",
        )
        for name in svg_names:
            asset = assets_dir / name
            self.assertTrue(asset.is_file(), f"Missing visual asset: .github/assets/{name}")
            self.assertGreater(asset.stat().st_size, 0, f"Empty visual asset: .github/assets/{name}")
            raw_svg = asset.read_text(encoding="utf-8")
            self.assertNotIn("<!DOCTYPE", raw_svg.upper(), f"DOCTYPE forbidden in SVG: {name}")
            self.assertNotIn("<!ENTITY", raw_svg.upper(), f"ENTITY forbidden in SVG: {name}")
            root = ET.fromstring(raw_svg)
            self.assertTrue(root.tag.endswith("svg"), f"Invalid SVG root tag in {name}: {root.tag}")

        gif_asset = assets_dir / "audit-demo.gif"
        self.assertTrue(gif_asset.is_file(), "Missing visual asset: .github/assets/audit-demo.gif")
        self.assertGreater(gif_asset.stat().st_size, 0, "Empty visual asset: .github/assets/audit-demo.gif")
        gif_header = gif_asset.read_bytes()[:6]
        self.assertIn(gif_header, (b"GIF87a", b"GIF89a"), "audit-demo.gif missing valid GIF header")


if __name__ == "__main__":
    unittest.main()
