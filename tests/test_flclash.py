"""Offline tests for the FlClash route, using synthetic nodes on loopback.

Everything runs in temporary directories. launchctl is replaced by a stub, so the
host's services, settings and firewall are never touched. Tests that need mihomo,
macOS or Chrome are skipped where those are missing.
"""
import http.client
import importlib.util
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "skills/claude-ip-shield/flclash"
MAC = sys.platform == "darwin"
MIHOMO = shutil.which("mihomo")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Socks:
    """Records requested hosts, then refuses, so nothing is forwarded."""

    def __init__(self):
        self.hosts = []
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(3)
                try:
                    conn.recv(300)
                    conn.sendall(b"\5\0")
                    q = conn.recv(300)
                    if len(q) > 6:
                        self.hosts.append(q[5:5 + q[4]].decode() if q[3] == 3 else socket.inet_ntoa(q[4:8]))
                        conn.sendall(b"\5\5\0\1" + bytes(6))
                except OSError:
                    pass

    def close(self):
        # shutdown wakes the accept() that would otherwise keep the port open.
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


def address(host):
    try:
        return b"\1" + socket.inet_aton(host)
    except OSError:
        return b"\3" + bytes([len(host)]) + host.encode()


def tcp(port, host):
    with socket.create_connection(("127.0.0.1", port), 3) as s:
        s.settimeout(3)
        try:
            s.sendall(b"\5\1\0")
            s.recv(2)
            s.sendall(b"\5\1\0" + address(host) + struct.pack(">H", 443))
            s.recv(50)
            s.sendall(b"x")
            s.recv(1)
        except OSError:
            pass


def udp(port, host):
    with socket.create_connection(("127.0.0.1", port), 3) as s, \
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
        s.sendall(b"\5\1\0")
        s.recv(2)
        s.sendall(b"\5\3\0\1" + bytes(6))
        relay = struct.unpack(">H", s.recv(50)[8:10])[0]
        u.sendto(b"\0\0\0" + address(host) + struct.pack(">H", 443) + b"x", ("127.0.0.1", relay))
        time.sleep(0.5)


def relay(config):
    code = ("const {main}=require(process.argv[1]);let s='';process.stdin.on('data',d=>s+=d)"
            ".on('end',()=>process.stdout.write(JSON.stringify(main(JSON.parse(s)))))")
    return subprocess.run(["node", "-e", code, str(HERE / "flclash-relay.js")],
                          input=json.dumps(config), capture_output=True, text=True)


class Core:
    def __init__(self, text, port):
        self.dir = Path(tempfile.mkdtemp(dir="/tmp", prefix="egress-"))
        (self.dir / "c.yaml").write_text(text, encoding="utf-8")
        self.log = (self.dir / "log").open("w+")
        self.proc = subprocess.Popen([MIHOMO, "-d", str(self.dir), "-f", str(self.dir / "c.yaml")],
                                     stdout=self.log, stderr=self.log)
        for _ in range(60):
            try:
                socket.create_connection(("127.0.0.1", port), 1).close()
                return
            except OSError:
                time.sleep(0.1)
        output = self.output()
        self.close()
        raise RuntimeError("mihomo did not start: " + output[-500:])

    def output(self):
        self.log.flush()
        return (self.dir / "log").read_text()

    def close(self):
        self.proc.terminate()
        self.proc.wait(5)
        self.log.close()
        shutil.rmtree(self.dir)


class RelayScript(unittest.TestCase):
    base = {"proxies": [{"name": "claude-relay", "type": "direct"}],
            "proxy-groups": [{"name": "Main", "type": "select", "proxies": ["claude-relay"]}],
            "rules": ["DOMAIN-SUFFIX,claude.ai,Main", "MATCH,Main"]}

    def test_keeps_profile_and_avoids_name_collision(self):
        out = json.loads(relay(self.base).stdout)
        self.assertEqual(out["proxies"][:-1], self.base["proxies"])
        self.assertEqual(out["proxy-groups"], self.base["proxy-groups"])
        self.assertEqual(out["rules"][-2:], self.base["rules"])
        self.assertEqual(out["proxies"][-1], {"name": "claude-relay-local", "type": "socks5",
                                             "server": "127.0.0.1", "port": 17896, "udp": False})
        self.assertFalse([r for r in out["rules"][:-2] if "DIRECT" in r])

    def test_rejects_profile_using_the_reserved_port(self):
        for extra in ({"mixed-port": 17896}, {"listeners": [{"name": "x", "port": 17896}]}):
            result = relay({**self.base, **extra})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("must stay reserved", result.stderr)


@unittest.skipUnless(MIHOMO, "mihomo not installed")
class Routing(unittest.TestCase):
    def setUp(self):
        self.a, self.b = Socks(), Socks()
        self.addCleanup(self.a.close)
        self.addCleanup(self.b.close)

    def run_profile(self, with_relay):
        """a stands for the dedicated core, b for the subscription's own node."""
        port = free_port()
        cfg = {"mode": "rule", "log-level": "info", "bind-address": "127.0.0.1", "dns": {"enable": False},
               "proxies": [{"name": "airport", "type": "socks5", "server": "127.0.0.1",
                            "port": self.b.port, "udp": True}],
               "rules": ["DOMAIN-SUFFIX,claude.ai,airport", "MATCH,airport"]}
        if with_relay:
            cfg = json.loads(relay(cfg).stdout)
            cfg["proxies"][-1]["port"] = self.a.port
        cfg["mixed-port"] = port
        core = Core(json.dumps(cfg), port)
        try:
            for host in ("claude.ai", "api.anthropic.com", "160.79.104.10", "example.com"):
                tcp(port, host)
            for host in ("claude.ai", "160.79.104.10"):
                udp(port, host)
            return core.output()
        finally:
            core.close()

    def test_without_relay_claude_uses_the_subscription(self):
        self.run_profile(False)
        self.assertEqual(self.a.hosts, [])
        self.assertIn("claude.ai", self.b.hosts)

    def test_relay_moves_only_claude_and_rejects_udp(self):
        log = self.run_profile(True)
        self.assertEqual(set(self.a.hosts), {"claude.ai", "api.anthropic.com", "160.79.104.10"})
        self.assertEqual(set(self.b.hosts), {"example.com"})
        rejected = [line for line in log.splitlines() if "[UDP]" in line and "REJECT" in line]
        self.assertEqual(len(rejected), 2, log)

    def test_egress_is_closed_by_default_and_never_fails_over(self):
        port = free_port()
        text = (HERE / "egress.example.yaml").read_text(encoding="utf-8")
        # Loopback fixtures are unreachable through en0.
        text = text.replace("interface-name: en0\n", "").replace("#en0", "").replace("17896", str(port))
        for letter, stub in (("A", self.a), ("B", self.b)):
            text = text.replace(f'"<YOUR_NODE_{letter}_SERVER>"\n    port: 1080',
                                f'"127.0.0.1"\n    port: {stub.port}')
        self.assertNotIn('"<YOUR_', text)
        core = Core(text, port)
        self.addCleanup(core.close)

        tcp(port, "claude.ai")
        self.assertEqual((self.a.hosts, self.b.hosts), ([], []))

        control = http.client.HTTPConnection("localhost")
        control.sock = socket.socket(socket.AF_UNIX)
        control.sock.connect(str(core.dir / "control.sock"))
        control.request("PUT", "/proxies/claude-egress", json.dumps({"name": "residential-a"}),
                        {"Content-Type": "application/json"})
        self.assertEqual(control.getresponse().status, 204)
        control.close()
        tcp(port, "claude.ai")
        self.assertIn("claude.ai", self.a.hosts)

        self.a.close()
        tcp(port, "claude.ai")
        self.assertEqual(self.b.hosts, [])


@unittest.skipUnless(MAC and MIHOMO and shutil.which("swiftc"), "needs macOS, mihomo and swiftc")
class Setup(unittest.TestCase):
    STUB = """#!/bin/bash
# Runs the core from its plist in place of launchd. The menu app is never started.
label="${2##*/}"; label="${label%.plist}"
if [ "$1" = bootstrap ]; then label="${3##*/}"; label="${label%.plist}"; fi
pid="$HOME/$label.pid"
case "$1" in
  print) [ -f "$pid" ] ;;
  bootout) [ -f "$pid" ] || exit 3; kill "$(cat "$pid")" 2>/dev/null; rm -f "$pid" ;;
  bootstrap)
    case "$label" in
      *core) d="$HOME/.config/claude-egress"
             "$MIHOMO" -d "$d" -f "$d/egress.yaml" >/dev/null 2>&1 & echo $! > "$pid" ;;
      *) echo 999999 > "$pid" ;;
    esac ;;
esac
"""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(dir="/tmp", prefix="egress-"))
        self.addCleanup(shutil.rmtree, self.home)
        stubs = self.home / "bin"
        stubs.mkdir()
        for name, text in (("launchctl", self.STUB), ("nc", "#!/bin/sh\nexit ${NC_EXIT:-1}\n"),
                           ("ipconfig", "#!/bin/sh\n[ \"$2\" = en0 ]\n")):
            (stubs / name).write_text(text)
            (stubs / name).chmod(0o755)
        self.env = {"HOME": str(self.home), "MIHOMO": MIHOMO,
                    "PATH": f"{stubs}:{os.path.dirname(MIHOMO)}:/usr/bin:/bin:/usr/sbin:/sbin"}
        self.config = self.home / ".config/claude-egress/egress.yaml"
        self.addCleanup(self.run_setup, "uninstall")

    def run_setup(self, action, **extra):
        return subprocess.run(["/bin/bash", str(HERE / "setup.sh"), action], env={**self.env, **extra},
                              capture_output=True, text=True, timeout=120)

    def test_check_writes_nothing_and_reports_a_port_conflict(self):
        self.assertEqual(self.run_setup("check").returncode, 0)
        conflict = self.run_setup("check", NC_EXIT="0")
        self.assertEqual(conflict.returncode, 1)
        self.assertIn("conflict", conflict.stdout)
        self.assertEqual([p.name for p in self.home.iterdir()], ["bin"])

    def test_install_switch_and_uninstall(self):
        first = self.run_setup("install")
        self.assertEqual(first.returncode, 4, first.stderr)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.home / "Applications/Claude Route.app").exists())

        text = self.config.read_text().replace("17896", str(free_port()))
        for letter in "AB":
            text = text.replace(f"<YOUR_NODE_{letter}_SERVER>", "127.0.0.1")
        self.config.write_text(text)
        settings = self.home / ".claude/settings.json"
        settings.parent.mkdir()
        settings.write_text('{"model": "keep", "env": {"OTHER": "1", "HTTP_PROXY": "old"}}')

        for _ in range(2):  # Running it again must be safe.
            done = self.run_setup("install")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("Current route: REJECT", done.stdout)
        pinned = json.loads(settings.read_text())
        self.assertEqual((pinned["model"], pinned["env"]["OTHER"]), ("keep", "1"))
        self.assertEqual(pinned["env"]["HTTP_PROXY"], "http://127.0.0.1:17896")
        backups = list(settings.parent.glob("*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertIn('"old"', backups[0].read_text())

        app = self.home / "Applications/Claude Route.app/Contents/MacOS/ClaudeRoute"

        def route(*args):
            return subprocess.run([app, "--socket", self.config.parent / "control.sock", *args],
                                  capture_output=True, text=True)

        self.assertEqual(route("--select", "residential-b").stdout.strip(), "residential-b")
        self.assertEqual(route("--select", "DIRECT").returncode, 1)
        self.assertEqual(route("--status").stdout.strip(), "residential-b")
        self.assertEqual(route("--select", "REJECT").stdout.strip(), "REJECT")

        self.assertEqual(self.run_setup("uninstall").returncode, 0)
        self.assertFalse(app.exists())
        self.assertTrue(self.config.exists())


@unittest.skipUnless(MAC, "needs macOS")
class Firewall(unittest.TestCase):
    def show(self, what):
        return subprocess.run(["sh", str(HERE / "killswitch.sh"), what], capture_output=True, text=True, check=True).stdout

    def test_rules_and_daemon_are_valid(self):
        rules = self.show("print-rules")
        self.assertLess(rules.index("pass out quick on { utun0 "), rules.index("block return out quick"))
        with tempfile.NamedTemporaryFile("w") as f:
            f.write(rules)
            f.flush()
            parsed = subprocess.run(["/sbin/pfctl", "-nf", f.name], capture_output=True, text=True)
        self.assertEqual(parsed.returncode, 0, parsed.stderr)
        subprocess.run(["plutil", "-lint", "-"], input=self.show("print-daemon"), text=True,
                       check=True, capture_output=True)


class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("claude_browser", HERE / "claude_browser.py")
        cls.browser = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.browser)

    def test_preferences_keep_existing_values(self):
        out = self.browser.preferences({"webrtc": {"x": 1}, "homepage": "h"})
        self.assertEqual(out["homepage"], "h")
        self.assertEqual(out["webrtc"], {"x": 1, "ip_handling_policy": "disable_non_proxied_udp"})

    @unittest.skipUnless(MAC and os.path.exists("/Applications/Google Chrome.app"), "needs Chrome")
    def test_chrome_uses_only_the_proxy(self):
        """The proxy sees the page request. A local STUN listener must see no UDP."""
        seen = []
        proxy = socket.create_server(("127.0.0.1", 0))
        stun = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        stun.bind(("0.0.0.0", 0))
        stun.settimeout(0.2)
        page = ("<script>const p=new RTCPeerConnection({iceServers:[{urls:'stun:127.0.0.1:%d'}]});"
                "p.createDataChannel('x');p.createOffer().then(o=>p.setLocalDescription(o));"
                "setTimeout(()=>fetch('/done'),4000)</script>" % stun.getsockname()[1]).encode()

        def serve():
            while True:
                try:
                    conn, _ = proxy.accept()
                except OSError:
                    return
                with conn:
                    conn.settimeout(3)
                    try:
                        seen.append(conn.recv(4000).split(b"\r\n")[0].decode())
                        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n"
                                     b"Content-Length: %d\r\n\r\n%s" % (len(page), page))
                    except OSError:
                        pass

        threading.Thread(target=serve, daemon=True).start()
        profile = Path(tempfile.mkdtemp(prefix="egress-"))
        self.browser.prepare(profile)
        flags = [f.replace("17896", str(proxy.getsockname()[1])) for f in self.browser.FLAGS]
        chrome = subprocess.Popen([self.browser.CHROME, f"--user-data-dir={profile}", *flags, "--headless=new",
                                   "http://leak-check.invalid/"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        packets = 0
        try:
            deadline = time.time() + 30
            while time.time() < deadline and not any("/done" in line for line in seen):
                try:
                    stun.recvfrom(2000)
                    packets += 1
                except OSError:
                    pass
        finally:
            chrome.terminate()
            chrome.wait(10)
            proxy.close()
            stun.close()
            shutil.rmtree(profile, ignore_errors=True)
        self.assertTrue(any("leak-check.invalid/done" in line for line in seen), seen)
        self.assertEqual(packets, 0)


if __name__ == "__main__":
    unittest.main()
