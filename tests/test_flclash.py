"""Offline tests for the FlClash Layer 1/3 scripts and Claude UDP reject rules.

Everything runs in temporary directories with synthetic loopback nodes and
TEST-NET-2 addresses. launchctl is replaced by a stub, so host services,
settings, and firewall are never touched. Tests that start services or bind
fixed port 17896 require FLCLASH_LIVE_PORT_TESTS=1 (set only on GitHub-hosted CI).
"""
import http.client
import http.server
import importlib.util
import json
import os
import plistlib
import re
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urlencode

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "skills/claude-ip-shield/flclash"
TEMPLATES = ROOT / "skills/claude-ip-shield/templates"
MAC = sys.platform == "darwin"
MIHOMO = shutil.which("mihomo")
LIVE_PORT_TESTS = os.environ.get("FLCLASH_LIVE_PORT_TESTS") == "1"

# Fixed synthetic TEST-NET-2 mappings (RFC 5737) so mihomo never hits real DNS.
TEST_HOSTS = {
    "claude.ai": "198.51.100.10",
    "api.anthropic.com": "198.51.100.11",
    "example.com": "198.51.100.20",
}

# mihomo logs through logrus, so the message ends with a closing quote.
LOG_END = r'(?=["\s]|$)'


def tcp_rule(target, suffix, outbound):
    """Pattern for a TCP connection routed by a DOMAIN-SUFFIX rule to an outbound or group."""
    return (rf"\[TCP\].* {re.escape(target)} match DomainSuffix\({re.escape(suffix)}\) "
            rf"using {re.escape(outbound)}(?:\[[^\]]+\])?" + LOG_END)


def udp_reject(target):
    """Pattern for a UDP session rejected by an AND rule."""
    return rf"\[UDP\].* {re.escape(target)} match AND\(.* using REJECT" + LOG_END


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def free_udp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def recv_exact(sock, count):
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise EOFError(f"expected {count} bytes, got {len(buf)}")
        buf.extend(chunk)
    return bytes(buf)


def recv_address(sock, atyp):
    """Read a SOCKS5 address and port."""
    if atyp == 1:
        host = socket.inet_ntoa(recv_exact(sock, 4))
    elif atyp == 3:
        host = recv_exact(sock, recv_exact(sock, 1)[0]).decode()
    elif atyp == 4:
        host = socket.inet_ntop(socket.AF_INET6, recv_exact(sock, 16))
    else:
        raise RuntimeError(f"invalid SOCKS5 ATYP: {atyp}")
    return host, struct.unpack(">H", recv_exact(sock, 2))[0]


def load_yaml_via_ruby(yaml_text):
    """Parse YAML using Ruby stdlib YAML (no external Python dependency)."""
    code = "require 'yaml'; require 'json'; STDOUT.write(JSON.generate(YAML.safe_load(STDIN.read, aliases: true)))"
    res = subprocess.run(["ruby", "-e", code], input=yaml_text, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


class HealthServer:
    """Loopback HTTP responder for the HEAD health checks of fallback groups."""

    def __init__(self):
        head_seen = self.head_seen = threading.Event()
        replies_enabled = self.replies_enabled = threading.Event()
        replies_enabled.set()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self):
                head_seen.set()
                if not replies_enabled.wait(4):
                    return
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, format, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def wait_head(self, timeout=5.0):
        return self.head_seen.wait(timeout)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Socks:
    """SOCKS5 node that records requested TCP hosts and UDP (ip, port, payload) tuples and forwards nothing.

    Two kinds of connections are not test traffic and are not recorded: health checks to
    127.0.0.1:health_port, which are relayed, and the readiness probe of Core.
    """

    def __init__(self, health_port):
        self.hosts = []
        self.udp_packets = []
        self.changed = threading.Condition()
        self.health_port = health_port
        self.health_seen = threading.Event()
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        # A short timeout lets close() end the accept loop on every platform.
        self.sock.settimeout(0.2)
        self.closed = False
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def clear(self):
        with self.changed:
            self.hosts.clear()
            self.udp_packets.clear()

    def _record(self, log, item):
        with self.changed:
            log.append(item)
            self.changed.notify_all()

    def _wait(self, log, expected, timeout=5.0):
        with self.changed:
            return self.changed.wait_for(lambda: set(expected) <= set(log), timeout)

    def wait_tcp(self, hosts):
        return self._wait(self.hosts, hosts)

    def wait_udp(self, packets):
        return self._wait(self.udp_packets, packets)

    def _serve(self):
        while not self.closed:
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        with conn:
            conn.settimeout(5)
            try:
                recv_exact(conn, recv_exact(conn, 2)[1])
                conn.sendall(b"\5\0")
                _, cmd, _, atyp = recv_exact(conn, 4)
                host, port = recv_address(conn, atyp)
                if cmd == 3:
                    self._relay_udp(conn)
                    return
                conn.sendall(b"\5\0\0\1" + bytes(6))
                if (host, port) == ("127.0.0.1", self.health_port):
                    with socket.create_connection((host, port), 3) as upstream:
                        upstream.sendall(conn.recv(4096))
                        self.health_seen.set()
                        conn.sendall(upstream.recv(4096))
                elif host != Core.SENTINEL:
                    self._record(self.hosts, host)
            except (OSError, EOFError):
                pass

    def _relay_udp(self, conn):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            u.bind(("127.0.0.1", 0))
            u.settimeout(5)
            conn.sendall(b"\5\0\0\1" + socket.inet_aton("127.0.0.1") + struct.pack(">H", u.getsockname()[1]))
            while True:
                packet = u.recv(4096)
                if len(packet) >= 10 and packet[3] == 1:
                    host, port = socket.inet_ntoa(packet[4:8]), struct.unpack(">H", packet[8:10])[0]
                    self._record(self.udp_packets, (host, port, packet[10:]))
                else:
                    self._record(self.udp_packets, ("unexpected", 0, packet))

    def close(self):
        self.closed = True
        self.thread.join()
        self.sock.close()


def address(host):
    try:
        return b"\1" + socket.inet_aton(host)
    except OSError:
        return b"\3" + bytes([len(host)]) + host.encode()


def socks_request(sock, cmd, host, port):
    """Open a SOCKS5 session, send one request, and return the port of the successful reply."""
    sock.settimeout(3)
    sock.sendall(b"\5\1\0")
    greeting = recv_exact(sock, 2)
    if greeting != b"\5\0":
        raise RuntimeError(f"unexpected SOCKS5 greeting: {greeting!r}")
    sock.sendall(bytes([5, cmd, 0]) + address(host) + struct.pack(">H", port))
    version, reply, _, atyp = recv_exact(sock, 4)
    if (version, reply) != (5, 0):
        raise RuntimeError(f"SOCKS5 request for {host} failed: version={version} reply={reply}")
    return recv_address(sock, atyp)[1]


def tcp(port, host, dst_port=443):
    """Send a SOCKS5 TCP CONNECT. mihomo accepts it before it routes the connection."""
    with socket.create_connection(("127.0.0.1", port), 3) as s:
        socks_request(s, 1, host, dst_port)


def udp_send(port, host, dst_port, payload):
    """Send one datagram through a UDP association. The returned sockets keep the association open."""
    s = socket.create_connection(("127.0.0.1", port), 3)
    relay_port = socks_request(s, 3, "0.0.0.0", 0)
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u.sendto(b"\0\0\0" + address(host) + struct.pack(">H", dst_port) + payload, ("127.0.0.1", relay_port))
    return s, u


def relay(config):
    code = ("const {main}=require(process.argv[1]);let s='';process.stdin.on('data',d=>s+=d)"
            ".on('end',()=>process.stdout.write(JSON.stringify(main(JSON.parse(s)))))")
    return subprocess.run(["node", "-e", code, str(HERE / "flclash-relay.js")],
                          input=json.dumps(config), capture_output=True, text=True)


class Core:
    """A mihomo process in its own directory, ready once its tunnel routes connections."""

    # The listener answers SOCKS5 greetings slightly before the tunnel starts routing, and early
    # connections are dropped. A logged connection to this TEST-NET-1 address proves routing works.
    SENTINEL = "192.0.2.1"

    def __init__(self, text, port, timeout=15.0):
        self.dir = Path(tempfile.mkdtemp(prefix="egress-"))
        (self.dir / "c.yaml").write_text(text, encoding="utf-8")
        self.log = (self.dir / "log").open("w")
        self.proc = subprocess.Popen([MIHOMO, "-d", str(self.dir), "-f", str(self.dir / "c.yaml")],
                                     stdout=self.log, stderr=self.log)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and self.proc.poll() is None:
            try:
                tcp(port, self.SENTINEL)
            except (OSError, EOFError, RuntimeError):
                time.sleep(0.1)
                continue
            if not self.missing([rf"\[TCP\].*{re.escape(self.SENTINEL)}:443"], timeout=0.5):
                return
        output = self.output()
        self.close()
        raise RuntimeError(f"mihomo did not become ready (exit {self.proc.returncode}): " + output[-1000:])

    def missing(self, patterns, timeout=5.0, after=0):
        """Wait until every pattern matches a log line written after the given offset; return those that never did."""
        deadline = time.monotonic() + timeout
        while True:
            text = self.output()[after:]
            left = [p for p in patterns if not re.search(p, text)]
            if not left or time.monotonic() >= deadline:
                return left
            time.sleep(0.05)

    def output(self):
        return (self.dir / "log").read_text(encoding="utf-8", errors="replace")

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)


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
        direct = [r for r in out["rules"][:-2] if ",DIRECT," in r]
        self.assertTrue(direct)
        self.assertTrue(all(r.startswith(("IP-CIDR,", "IP-CIDR6,")) for r in direct))
        self.assertEqual(out["rules"][:len(direct)], direct)

    def test_includes_all_published_inbound_ranges(self):
        out = json.loads(relay(self.base).stdout)
        injected = out["rules"][:-2]
        for cidr in ("IP-CIDR,160.79.104.0/23", "IP-CIDR,153.61.224.0/22", "IP-CIDR6,2607:6bc0::/48"):
            self.assertIn(f"AND,((NETWORK,UDP),({cidr},no-resolve)),REJECT", injected)
            self.assertIn(f"{cidr},claude-relay-local,no-resolve", injected)

    def test_rejects_profile_using_the_reserved_port(self):
        for extra in ({"mixed-port": 17896}, {"listeners": [{"name": "x", "port": 17896}]}):
            result = relay({**self.base, **extra})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("must stay reserved", result.stderr)


@unittest.skipUnless(MIHOMO, "mihomo not installed")
class Routing(unittest.TestCase):
    """Stub a is the protected Claude node, stub b is the everyday subscription node."""

    CLAUDE_IPS = {TEST_HOSTS["claude.ai"], TEST_HOSTS["api.anthropic.com"]}
    RANGE_IPS = {"160.79.104.10", "153.61.224.10"}
    UDP_TARGETS = [(host, port) for host in ("claude.ai", "api.anthropic.com") for port in (443, 8443)]
    UDP_PACKETS = {(TEST_HOSTS[host], port, f"{host}-{port}".encode()) for host, port in UDP_TARGETS}
    # The rules before every matched process and domain got its own UDP reject.
    OLD_RULES = [
        "AND,((PROCESS-NAME,Claude),(NETWORK,UDP),(DST-PORT,443)),REJECT",
        "DOMAIN-SUFFIX,claude.ai,Claude-Shield",
        "DOMAIN-SUFFIX,api.anthropic.com,Claude-Shield",
        "MATCH,everyday-udp",
    ]

    def setUp(self):
        self.hc = HealthServer()
        self.addCleanup(self.hc.close)
        self.a = Socks(self.hc.port)
        self.addCleanup(self.a.close)
        self.b = Socks(self.hc.port)
        self.addCleanup(self.b.close)

    def config(self, proxies, rules):
        return {
            "mode": "rule",
            "log-level": "info",
            "bind-address": "127.0.0.1",
            "mixed-port": free_port(),
            "hosts": dict(TEST_HOSTS),
            "dns": {"enable": True, "use-hosts": True, "nameserver": ["127.0.0.1:1"]},
            "proxies": [{"name": name, "type": "socks5", "server": "127.0.0.1", "port": stub.port, "udp": udp}
                        for name, stub, udp in proxies],
            "rules": rules,
        }

    def start_core(self, text, port):
        core = Core(text, port)
        self.addCleanup(core.close)
        return core

    def send_udp(self, port, host, dst_port, payload):
        for sock in udp_send(port, host, dst_port, payload):
            self.addCleanup(sock.close)

    def assert_logged(self, core, *patterns, after=0):
        self.assertEqual(core.missing(patterns, after=after), [], core.output())

    def run_profile(self, with_relay):
        cfg = self.config([("airport", self.b, True)], ["DOMAIN-SUFFIX,claude.ai,airport", "MATCH,airport"])
        if with_relay:
            cfg = json.loads(relay(cfg).stdout)
            cfg["proxies"][-1]["port"] = self.a.port
        port = cfg["mixed-port"]
        core = self.start_core(json.dumps(cfg), port)
        for host in ("claude.ai", "api.anthropic.com", *self.RANGE_IPS, "example.com"):
            tcp(port, host)
        for host in ("claude.ai", *self.RANGE_IPS):
            self.send_udp(port, host, 443, f"relay-{host}".encode())
        return core

    def test_without_relay_claude_uses_the_subscription(self):
        core = self.run_profile(False)
        self.assertTrue(self.b.wait_tcp(self.CLAUDE_IPS | self.RANGE_IPS | {TEST_HOSTS["example.com"]}), core.output())
        self.assertTrue(self.b.wait_udp({(TEST_HOSTS["claude.ai"], 443, b"relay-claude.ai")}), core.output())
        self.assert_logged(core, tcp_rule("claude.ai:443", "claude.ai", "airport"))
        self.assertEqual(self.a.hosts, [])

    def test_relay_moves_only_claude_and_rejects_udp(self):
        core = self.run_profile(True)
        self.assertTrue(self.a.wait_tcp(self.CLAUDE_IPS | self.RANGE_IPS), core.output())
        self.assertTrue(self.b.wait_tcp({TEST_HOSTS["example.com"]}), core.output())
        self.assert_logged(
            core,
            tcp_rule("claude.ai:443", "claude.ai", "claude-relay"),
            tcp_rule("api.anthropic.com:443", "anthropic.com", "claude-relay"),
            *(udp_reject(f"{host}:443") for host in ("claude.ai", *self.RANGE_IPS)),
        )
        self.assertEqual(set(self.a.hosts), self.CLAUDE_IPS | self.RANGE_IPS)
        self.assertEqual(set(self.b.hosts), {TEST_HOSTS["example.com"]})
        self.assertEqual((self.a.udp_packets, self.b.udp_packets), ([], []))

    def start_dedicated_core(self):
        port = free_port()
        config = load_yaml_via_ruby((HERE / "egress.example.yaml").read_text(encoding="utf-8"))
        config["log-level"] = "info"
        config.pop("interface-name", None)
        config["dns"] = {"enable": False}
        config["listeners"][0]["port"] = port
        config["proxy-groups"][1]["url"] = f"http://127.0.0.1:{self.hc.port}/"
        for node, stub in zip(config["proxies"], (self.a, self.b)):
            node.update(server="127.0.0.1", port=stub.port)
        # If the pinned listener were to fall through to normal routing, this
        # reachable SOCKS server would observe the request.
        everyday = Socks(self.hc.port)
        self.addCleanup(everyday.close)
        config["proxies"].append({"name": "everyday", "type": "socks5", "server": "127.0.0.1", "port": everyday.port})
        config["rules"] = ["MATCH,everyday"]
        core = self.start_core(json.dumps(config, ensure_ascii=False), port)

        control = http.client.HTTPConnection("localhost")
        control.sock = socket.socket(socket.AF_UNIX)
        self.addCleanup(control.close)
        control.sock.settimeout(3)
        control.sock.connect(str(core.dir / "control.sock"))

        def call(method, path, route=None):
            body = json.dumps({"name": route}) if route else None
            control.request(method, path, body, {"Content-Type": "application/json"})
            res = control.getresponse()
            return res.status, json.loads(raw) if (raw := res.read()) else None

        return port, core, everyday, call

    def check_dedicated_delays(self, call):
        query = urlencode({"timeout": 800, "url": f"http://127.0.0.1:{self.hc.port}/"})
        return call("GET", f"/group/{quote('🔒 Anthropic', safe='')}/delay?{query}")

    def assert_selected(self, call, group, member):
        status, state = call("GET", f"/proxies/{quote(group, safe='')}")
        self.assertEqual(status, 200, state)
        self.assertEqual(state["now"], member, state)

    def test_egress_starts_blocked_then_fails_over_only_to_backup(self):
        port, core, everyday, call = self.start_dedicated_core()
        self.assert_selected(call, "claude-egress", "REJECT")
        tcp(port, "claude.ai")
        self.assert_logged(core, r"\[TCP\].*claude\.ai:443 using claude-egress\[REJECT\]" + LOG_END)
        self.assertEqual((self.a.hosts, self.b.hosts, everyday.hosts), ([], [], []))

        self.assertEqual(call("PUT", "/proxies/claude-egress", "🔒 Anthropic")[0], 204)
        self.assert_selected(call, "🔒 Anthropic", "residential-a")
        tcp(port, "claude.ai")
        self.assertTrue(self.a.wait_tcp({"claude.ai"}), core.output())
        self.assertEqual(self.b.hosts, [])

        self.a.close()
        status, delays = self.check_dedicated_delays(call)
        self.assertEqual(status, 200, delays)
        self.assertIn("residential-b", delays)
        self.assert_selected(call, "🔒 Anthropic", "residential-b")
        tcp(port, "claude.ai")
        self.assertTrue(self.b.wait_tcp({"claude.ai"}), core.output())

        self.b.close()
        status, delays = self.check_dedicated_delays(call)
        self.assertEqual(status, 504, delays)
        self.assertEqual(delays["message"], "get delay: all proxies timeout")
        self.assert_selected(call, "🔒 Anthropic", "residential-a")

        # A reachable local HTTP service would answer if the request went DIRECT.
        direct_target = HealthServer()
        self.addCleanup(direct_target.close)
        before = len(core.output())
        with socket.create_connection(("127.0.0.1", port), 3) as client:
            socks_request(client, 1, "127.0.0.1", direct_target.port)
            try:
                client.sendall(b"HEAD / HTTP/1.0\r\n\r\n")
                client.settimeout(1)
                response = client.recv(1)
            except (socket.timeout, ConnectionResetError):
                response = b""
            self.assertEqual(response, b"", core.output())
        self.assert_logged(
            core,
            rf"\[TCP\] dial claude-egress .*127\.0\.0\.1:{direct_target.port} error: .*127\.0\.0\.1:{self.a.port}",
            after=before,
        )
        self.assertFalse(direct_target.head_seen.is_set())
        self.assertEqual((self.a.hosts, self.b.hosts, everyday.hosts), (["claude.ai"], ["claude.ai"], []))

    def test_egress_retries_primary_when_only_probes_timeout(self):
        self.hc.replies_enabled.clear()
        port, core, everyday, call = self.start_dedicated_core()
        self.assertEqual(call("PUT", "/proxies/claude-egress", "🔒 Anthropic")[0], 204)
        status, delays = self.check_dedicated_delays(call)
        self.assertTrue(self.hc.wait_head(), "the health endpoint must receive a request before timing out")
        self.assertTrue(self.a.health_seen.is_set(), "primary SOCKS must forward a health request")
        self.assertTrue(self.b.health_seen.is_set(), "backup SOCKS must forward a health request")
        self.assertEqual(status, 504, delays)
        self.assertEqual(delays["message"], "get delay: all proxies timeout")
        self.assert_selected(call, "🔒 Anthropic", "residential-a")

        tcp(port, "claude.ai")
        self.assertTrue(self.a.wait_tcp({"claude.ai"}), core.output())
        self.assertEqual((self.b.hosts, everyday.hosts), ([], []))

        self.assertEqual(call("PUT", "/proxies/claude-egress", "REJECT")[0], 204)
        self.assert_selected(call, "claude-egress", "REJECT")
        self.a.clear()
        before = len(core.output())
        tcp(port, "claude.ai")
        self.assert_logged(core, r"\[TCP\].*claude\.ai:443 using claude-egress\[REJECT\]" + LOG_END, after=before)
        self.assertEqual((self.a.hosts, self.b.hosts, everyday.hosts), ([], [], []))

    def run_udp_case(self, cfg):
        """Send TCP and UDP for both Claude domains, and check that TCP always uses the protected node."""
        self.a.clear()
        self.b.clear()
        port = cfg["mixed-port"]
        core = self.start_core(json.dumps(cfg), port)
        for host in ("claude.ai", "api.anthropic.com"):
            tcp(port, host)
        self.assertTrue(self.a.wait_tcp(self.CLAUDE_IPS), core.output())
        self.assert_logged(core, tcp_rule("claude.ai:443", "claude.ai", "Claude-Shield"))
        for host, dst_port in self.UDP_TARGETS:
            self.send_udp(port, host, dst_port, f"{host}-{dst_port}".encode())
        return core

    def protected_group(self, group):
        """Point the health check of a fallback group at the local responder."""
        return {**group, "url": f"http://127.0.0.1:{self.hc.port}/hc", "interval": 300}

    def old_rules_config(self, protected_udp):
        cfg = self.config([("claude-node", self.a, protected_udp), ("everyday-udp", self.b, True)], self.OLD_RULES)
        cfg["proxy-groups"] = [self.protected_group({
            "name": "Claude-Shield", "type": "fallback", "empty-fallback": "REJECT", "proxies": ["claude-node", "REJECT"],
        })]
        return cfg

    def test_udp_repro_old_rules_udp_off_falls_through(self):
        """Old rules without a domain UDP reject send UDP to everyday-udp when the protected node has udp: false."""
        core = self.run_udp_case(self.old_rules_config(protected_udp=False))
        self.assertTrue(self.b.wait_udp(self.UDP_PACKETS), core.output())
        self.assertEqual((self.a.udp_packets, self.b.hosts), ([], []))
        self.assertTrue(self.hc.wait_head(), "expected a HEAD health check")

    def test_udp_old_rules_udp_on_stays_on_claude_node(self):
        core = self.run_udp_case(self.old_rules_config(protected_udp=True))
        self.assertTrue(self.a.wait_udp(self.UDP_PACKETS), core.output())
        self.assertEqual((self.b.udp_packets, self.b.hosts), ([], []))

    def assert_override_rejects_udp(self, build):
        """build(base config) must return a config that keeps TCP on the protected node and rejects all Claude UDP."""
        for protected_udp in (False, True):
            with self.subTest(protected_udp=protected_udp):
                backup = Socks(self.hc.port)
                self.addCleanup(backup.close)
                base = self.config([("claude-node", self.a, protected_udp), ("claude-backup", backup, protected_udp),
                                    ("everyday-udp", self.b, True)], ["MATCH,everyday-udp"])
                core = self.run_udp_case(build(base))
                self.assert_logged(
                    core,
                    tcp_rule("api.anthropic.com:443", "anthropic.com", "Claude-Shield"),
                    *(udp_reject(f"{host}:{port}") for host, port in self.UDP_TARGETS),
                )
                self.assertEqual((self.a.udp_packets, self.b.udp_packets, self.b.hosts), ([], [], []))

    def test_udp_js_override_rejects_udp_with_udp_off_and_on(self):
        code = (
            "const {main}=require(process.argv[1]);let s='';process.stdin.on('data',d=>s+=d).on('end',()=>"
            "process.stdout.write(JSON.stringify(main(JSON.parse(s),"
            "{group:'Claude-Shield',proxies:['claude-node','claude-backup'],port:Number(process.argv[2])}))));"
        )

        def build(base):
            res = subprocess.run(["node", "-e", code, str(TEMPLATES / "clash-party-override.js"), str(free_port())],
                                 input=json.dumps(base), capture_output=True, text=True, check=True)
            cfg = json.loads(res.stdout)
            cfg["proxy-groups"] = [self.protected_group(g) if g["name"] == "Claude-Shield" else g
                                   for g in cfg["proxy-groups"]]
            return cfg

        self.assert_override_rejects_udp(build)

    def test_udp_yaml_override_rejects_udp_with_udp_off_and_on(self):
        parsed = load_yaml_via_ruby(
            (TEMPLATES / "clash-party-override.yaml").read_text(encoding="utf-8")
            .replace("<YOUR_CLAUDE_FAIL_CLOSED_GROUP>", "Claude-Shield")
            .replace('      - "<YOUR_CLEAN_RESIDENTIAL_NODE_1>"\n      - "<YOUR_CLEAN_RESIDENTIAL_NODE_2>"', '      - "claude-node"\n      - "claude-backup"')
        )
        group = parsed["+proxy-groups"][0]
        self.assertEqual((group["type"], group["proxies"], group["empty-fallback"]),
                         ("fallback", ["claude-node", "claude-backup", "REJECT"], "REJECT"))
        self.assert_override_rejects_udp(lambda base: {
            **base, "proxy-groups": [self.protected_group(group)], "rules": [*parsed["+rules"], *base["rules"]],
        })


def run_functions(script, body, home, shell="/bin/bash", extra_env=None):
    """Load the definitions of a script without its command dispatch, then run body with HOME set to a test directory."""
    text = (HERE / script).read_text(encoding="utf-8")
    definitions, dispatch, _ = text.partition('\ncase "${1:-}" in\n')
    assert dispatch, f"no command dispatch found in {script}"
    with tempfile.NamedTemporaryFile("w", suffix=".sh") as harness:
        harness.write(f"{definitions}\nsrc='{HERE}'\n{body}\n")
        harness.flush()
        env = {**os.environ, "HOME": str(home), **(extra_env or {})}
        return subprocess.run([shell, harness.name], env=env, capture_output=True, text=True, timeout=30)


class SetupValidationAndSettings(unittest.TestCase):
    """setup.sh functions that need neither launchd nor port 17896."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def validate(self, text):
        (self.home / "egress.yaml").write_text(text, encoding="utf-8")
        return run_functions("setup.sh", 'config="$HOME/egress.yaml"\nvalidate_config', self.home)

    def test_validate_config_accepts_valid_and_rejects_bad_inbounds_and_groups(self):
        example = (HERE / "egress.example.yaml").read_text(encoding="utf-8")
        # Unquoted values that YAML reads as a date or a symbol are ordinary passwords here.
        for password in ("secret", "2024-01-01", ":secret"):
            res = self.validate(example.replace("port: 1080", f"port: 1080\n    password: {password}", 1))
            self.assertEqual(res.returncode, 0, res.stderr)

        def valid():
            return {
                "tun": {"enable": False},
                "external-controller-unix": "control.sock",
                "proxies": [{"name": "res-a", "type": "socks5", "server": "127.0.0.1", "port": 1080}],
                "proxy-groups": [{"name": "claude-egress", "type": "select", "proxies": ["REJECT", "res-a"]}],
                "listeners": [{"name": "claude-only", "type": "mixed", "listen": "127.0.0.1", "port": 17896,
                               "udp": False, "proxy": "claude-egress"}],
            }

        self.assertEqual(self.validate(json.dumps(valid())).returncode, 0)

        cases = {key: {key: "127.0.0.1:17896"} for key in (
            "port", "socks-port", "mixed-port", "redir-port", "tproxy-port", "inbounds",
            "external-controller", "external-controller-tls", "external-controller-pipe",
            "external-controller-cors", "tunnels", "ss-config", "vmess-config", "tuic-server",
        )}
        cases["unix-egress-yaml"] = {"external-controller-unix": "egress.yaml"}
        cases["unix-missing"] = {"external-controller-unix": None}
        cases["dns-listen"] = {"dns": {"enable": True, "listen": "127.0.0.1:17896"}}
        cases["tun-enabled"] = {"tun": {"enable": True}}
        listener = valid()["listeners"][0]
        cases["second-listener"] = {"listeners": [listener, {**listener, "name": "other", "port": 7890}]}
        cases["string-port"] = {"listeners": [{**listener, "port": "17896"}]}
        cases["listener-udp"] = {"listeners": [{**listener, "udp": True}]}
        group = valid()["proxy-groups"][0]
        cases["reject-not-first"] = {"proxy-groups": [{**group, "proxies": ["res-a", "REJECT"]}]}
        for key, value in (("default-selected", "res-a"), ("use", ["sub"]), ("include-all", True)):
            cases[key] = {"proxy-groups": [{**group, key: value}]}
        for kind in ("direct", "dns", "reject", "pass"):
            cases[f"type-{kind}"] = {"proxies": [{"name": "res-a", "type": kind}]}
        cases["builtin-compatible"] = {"proxy-groups": [{**group, "proxies": ["REJECT", "COMPATIBLE"]}]}
        cases["nested-group"] = {"proxy-groups": [
            {**group, "proxies": ["REJECT", "inner"]}, {"name": "inner", "type": "select", "proxies": ["res-a"]},
        ]}
        for label, change in cases.items():
            with self.subTest(label=label):
                self.assertNotEqual(self.validate(json.dumps({**valid(), **change})).returncode, 0)

    def test_validate_dedicated_fallback_members_and_preserve_legacy_selector(self):
        sample = load_yaml_via_ruby((HERE / "egress.example.yaml").read_text(encoding="utf-8"))
        result = self.validate(json.dumps(sample, ensure_ascii=False))
        self.assertEqual(result.returncode, 0, result.stderr)
        selector, chain = sample["proxy-groups"]
        proxies = sample["proxies"]
        cases = {
            "fallback-direct": {"proxy-groups": [selector, {**chain, "proxies": ["residential-a", "DIRECT", "REJECT"]}]},
            "fallback-duplicate": {"proxy-groups": [selector, {**chain, "proxies": ["residential-a", "residential-a", "REJECT"]}]},
            "fallback-reject-first": {"proxy-groups": [selector, {**chain, "proxies": ["REJECT", "residential-a", "residential-b"]}]},
            "fallback-provider": {"proxy-groups": [selector, {**chain, "use": ["pool"]}]},
            "selector-extra-route": {"proxy-groups": [{**selector, "proxies": ["REJECT", "🔒 Anthropic", "residential-a"]}, chain]},
            "direct-type": {"proxies": [{**proxies[0], "type": "direct"}, proxies[1]]},
            "dialer-proxy": {"proxies": [{**proxies[0], "dialer-proxy": "pool"}, proxies[1]]},
        }
        for label, changes in cases.items():
            with self.subTest(label=label):
                self.assertNotEqual(self.validate(json.dumps({**sample, **changes}, ensure_ascii=False)).returncode, 0)
        sample["proxy-groups"] = [{**selector, "proxies": ["REJECT", "residential-a", "residential-b"]}]
        result = self.validate(json.dumps(sample, ensure_ascii=False))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_pin_cli_refuses_concurrent_changes_and_keeps_backups(self):
        script = (HERE / "setup.sh").read_text(encoding="utf-8")
        code = re.search(r"^pin_cli\(\) \{\n.*?<<'PY'\n(.*?)\nPY\n", script, re.DOTALL | re.MULTILINE).group(1)
        final_check = "    check_unchanged()\n    replace_attempted = True\n"
        replace = "    os.replace(draft, path)\n"
        report = 'print("Pinned Claude Code to 127.0.0.1:17896")'
        for anchor in (final_check, replace, report):
            self.assertEqual(code.count(anchor), 1, anchor)
        settings = self.home / "settings.json"
        old = '{"model": "keep", "env": {"HTTP_PROXY": "old"}}'

        def apply(before, anchor="", injected=""):
            """Run pin_cli apply on fresh settings and return (result, settings text, backups)."""
            for path in self.home.iterdir():
                path.unlink()
            if before is not None:
                settings.write_text(before, encoding="utf-8")
            res = subprocess.run(
                [sys.executable, "-c", code.replace(anchor, injected + anchor) if anchor else code,
                 "apply", str(settings), str(TEMPLATES / "claude-settings.env.json")],
                capture_output=True, text=True,
            )
            self.assertEqual(list(self.home.glob(".settings.json.*")), [], "draft left behind")
            return res, settings.read_text(encoding="utf-8") if settings.exists() else None, list(self.home.glob("*.bak"))

        # A change made by another program while pinning wins, and nothing is left behind.
        for before, injected, after in (
            (old, "path.write_text('{\"new\": 1}')", '{"new": 1}'),
            (None, "path.write_text('{\"new\": 1}')", '{"new": 1}'),
            (old, "path.unlink()", None),
        ):
            with self.subTest(injected=injected, before=before):
                res, text, backups = apply(before, final_check, f"    {injected}\n")
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("changed during install", res.stderr)
                self.assertEqual((text, backups), (after, []))

        # Once the replacement was attempted, the backup stays whatever happens.
        res, text, backups = apply(old, replace, "    raise PermissionError('simulated')\n")
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual((text, [b.read_text() for b in backups]), (old, [old]))
        res, text, backups = apply(old, report, "raise RuntimeError('simulated')\n")
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(json.loads(text)["env"]["HTTP_PROXY"], "http://127.0.0.1:17896")
        self.assertEqual([b.read_text() for b in backups], [old])

        # A termination signal cannot separate the final check from the replacement.
        res, text, backups = apply(old, final_check, "    os.kill(os.getpid(), signal.SIGTERM)\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual((json.loads(text)["model"], len(backups)), ("keep", 1))

    def test_cleanup_commit_state_and_concurrent_modify_rolls_back(self):
        env = json.loads((TEMPLATES / "claude-settings.env.json").read_text(encoding="utf-8"))["env"]
        settings = self.home / ".claude/settings.json"
        settings.parent.mkdir()
        rollback_dir = self.home / "rollback"
        body = (
            f"rollback_dir='{rollback_dir}'\n"
            "rollback_armed=1 pin_attempted=1 core_touched=1 menu_touched=1\n"
            "stop() { echo \"stop $1\"; }\n"
            "restore_plist() { echo \"restore $1 $2\"; }\n"
            "cleanup_on_exit 7\n"
        )
        rolled_back = ["stop local.claude-egress.menu", "stop local.claude-egress.core",
                       "restore local.claude-egress.core 0", "restore local.claude-egress.menu 0"]
        for label, content, events, keeps_snapshots in (
            ("changed by another program", '{"env": {"A": "1"}}', rolled_back, False),
            ("missing", None, rolled_back, False),
            ("already pinned", json.dumps({"env": env}), [], False),
            ("unreadable", "{broken json", [], True),
        ):
            with self.subTest(settings=label):
                rollback_dir.mkdir(exist_ok=True)
                settings.unlink(missing_ok=True)
                if content is not None:
                    settings.write_text(content, encoding="utf-8")
                res = run_functions("setup.sh", body, self.home)
                self.assertEqual(res.returncode, 7, res.stderr)
                self.assertEqual(res.stdout.splitlines(), events)
                self.assertEqual(rollback_dir.exists(), keeps_snapshots)
                self.assertEqual("snapshots preserved" in res.stderr, keeps_snapshots)
                self.assertEqual(settings.read_text(encoding="utf-8") if settings.exists() else None, content)

    def test_restart_old_core_requires_port_ownership_and_socks5(self):
        for owns, speaks in ((False, True), (True, False), (True, True)):
            with self.subTest(owns_port=owns, speaks_socks5=speaks):
                res = run_functions("setup.sh", (
                    "launchctl() { :; }\n"
                    "sleep() { :; }\n"
                    f"core_owns_port() {{ {str(owns).lower()}; }}\n"
                    f"port_speaks_socks5() {{ {str(speaks).lower()}; }}\n"
                    'restart_old_service "$core"\n'
                ), self.home)
                self.assertEqual(res.returncode == 0, owns and speaks, res.stderr)
                self.assertEqual("did not become ready" in res.stderr, not (owns and speaks))

    def test_plist_symlink_and_hardlink_rejected(self):
        agents = self.home / "Library/LaunchAgents"
        agents.mkdir(parents=True)
        cfg = self.home / ".config/claude-egress"
        route = self.home / "Applications/Claude Route.app/Contents/MacOS/ClaudeRoute"
        core_args = ["-d", str(cfg), "-f", str(cfg / "egress.yaml")]
        core = {"Label": "local.claude-egress.core", "ProgramArguments": ["/opt/homebrew/bin/mihomo", *core_args]}
        menu = {"Label": "local.claude-egress.menu", "ProgramArguments": [str(route), "--socket", str(cfg / "control.sock")]}

        def check(name):
            return run_functions("setup.sh", f"check_plist_safe local.claude-egress.{name}", self.home).returncode

        # Links are refused, and both the link and its target stay untouched.
        plist = agents / "local.claude-egress.core.plist"
        target = self.home / "user-managed.plist"
        target.write_bytes(plistlib.dumps(core))
        for link in (plist.symlink_to, lambda path: os.link(path, plist)):
            link(target)
            self.assertNotEqual(check("core"), 0)
            self.assertEqual(target.read_bytes(), plistlib.dumps(core))
            plist.unlink()

        for name, data, accepted in (
            ("core", core, True),
            ("core", {**core, "ProgramArguments": ["/usr/local/bin/mihomo", *core_args]}, True),
            ("menu", menu, True),
            ("core", {**core, "Label": "other.label"}, False),
            ("core", {**core, "Program": "/usr/bin/true"}, False),
            ("core", {**core, "ProgramArguments": ["/opt/homebrew/bin/mihomo", "-d", "/other", "-f", "/other/c.yaml"]}, False),
            ("core", {**core, "ProgramArguments": ["/opt/homebrew/bin/mihomo"]}, False),
            ("menu", {**menu, "ProgramArguments": [str(route), "--socket", "/other.sock"]}, False),
        ):
            with self.subTest(name=name, data=data):
                (agents / f"local.claude-egress.{name}.plist").write_bytes(plistlib.dumps(data))
                self.assertEqual(check(name) == 0, accepted)


@unittest.skipUnless(
    MAC and MIHOMO and shutil.which("swiftc") and LIVE_PORT_TESTS,
    "needs macOS, mihomo, swiftc, and FLCLASH_LIVE_PORT_TESTS=1",
)
class Setup(unittest.TestCase):
    CORE = "local.claude-egress.core"
    MENU = "local.claude-egress.menu"
    STUB = """#!/bin/bash
# Runs services in place of launchd and records every bootout and bootstrap.
# Like launchd, it forgets a service only after its process has exited.
set -eu
log="$HOME/launchctl.log"
label="${!#}"; label="${label##*/}"; label="${label%.plist}"
pidfile="$HOME/$label.pid"
case "$1" in
  print)
    [ -z "${PRINT_FAIL:-}" ] || exit 1
    [ -f "$pidfile" ] || exit 113
    printf 'gui/501/%s = {\\n\\tpid = %s\\n}\\n' "$label" "$(cat "$pidfile")"
    ;;
  bootout)
    echo "bootout $label" >> "$log"
    [ -z "${BOOTOUT_STAYS_LOADED:-}" ] || exit "${BOOTOUT_RC:-0}"
    [ -f "$pidfile" ] || exit 3
    pid="$(cat "$pidfile")"
    if grep -qx "$pid" "$HOME/spawned.pids" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      for _ in $(seq 100); do
        case "$(ps -o stat= -p "$pid" || true)" in "" | Z*) break ;; esac
        sleep 0.1
      done
    fi
    rm -f "$pidfile"
    exit "${BOOTOUT_RC:-0}"
    ;;
  bootstrap)
    marker="$(/usr/bin/python3 -c 'import plistlib,sys; print(plistlib.load(open(sys.argv[1],"rb")).get("Marker","generated"))' "$3")"
    echo "bootstrap $label $marker" >> "$log"
    d="$HOME/.config/claude-egress"
    case "$label" in
      *core) "$MIHOMO" -d "$d" -f "$d/egress.yaml" </dev/null >/dev/null 2>&1 & ;;
      *pac) /usr/bin/python3 "$d/pac_server.py" </dev/null >/dev/null 2>&1 & ;;
      *) sleep 60 </dev/null >/dev/null 2>&1 & ;;
    esac
    echo $! > "$pidfile"
    echo $! >> "$HOME/spawned.pids"
    ;;
esac
"""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="egress-"))
        self.children = []
        self.addCleanup(self._cleanup_services)
        (self.home / "bin").mkdir()
        self.stub("launchctl", self.STUB)
        self.stub("nc", "#!/bin/sh\nexit ${NC_EXIT:-1}\n")
        self.set_system_pac("")
        self.stub("networksetup", "#!/bin/sh\necho 'An asterisk (*) denotes that a network service is disabled.'\n")
        self.stub("ipconfig", "#!/bin/sh\n[ \"$2\" = en0 ]\n")
        self.env = {
            "HOME": str(self.home),
            "MIHOMO": MIHOMO,
            "PATH": f"{self.home}/bin:{os.path.dirname(MIHOMO)}:/usr/bin:/bin:/usr/sbin:/sbin",
        }
        self.config = self.home / ".config/claude-egress/egress.yaml"
        self.settings = self.home / ".claude/settings.json"
        self.agents = self.home / "Library/LaunchAgents"
        self.apps = self.home / "Applications"

    def _cleanup_services(self):
        if self.settings.parent.exists():
            self.settings.parent.chmod(0o700)
        (self.home / "bin/lsof").unlink(missing_ok=True)
        self.set_system_pac("")
        self.run_setup("pac-remove")
        self.run_setup("uninstall")
        pids = self.home / "spawned.pids"
        for pid in pids.read_text().split() if pids.exists() else []:
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                pass
        for child in self.children:
            child.wait()
        shutil.rmtree(self.home, ignore_errors=True)

    def stub(self, name, text):
        path = self.home / "bin" / name
        path.write_text(text)
        path.chmod(0o755)

    def set_system_pac(self, url):
        flag = int(bool(url))
        self.stub("scutil", f"#!/bin/sh\nprintf '<dictionary> {{\n  ProxyAutoConfigEnable : {flag}\n  ProxyAutoConfigURLString : {url}\n}}\n'\n")

    def stub_listener(self, pid):
        """Make lsof report one listener on 127.0.0.1:17896."""
        self.stub("lsof", f"#!/bin/sh\nprintf 'p{pid}\\nf3\\nn127.0.0.1:17896\\n'\n")

    def run_setup(self, action, script=HERE / "setup.sh", **extra):
        # The first install compiles ClaudeRoute.swift, which is slow on a cold runner.
        return subprocess.run(["/bin/bash", str(script), action], env={**self.env, **extra},
                              capture_output=True, text=True, timeout=300)

    def fill_in_nodes(self):
        """First install run, which only creates the node file, then replace its placeholders."""
        first = self.run_setup("install")
        self.assertEqual(first.returncode, 4, first.stderr)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.agents.exists() or self.apps.exists())
        text = self.config.read_text()
        for letter in "AB":
            text = text.replace(f"<YOUR_NODE_{letter}_SERVER>", "127.0.0.1")
        text = text.replace("https://api.anthropic.com/v1/models", "http://127.0.0.1:1/")
        self.config.write_text(text)

    def write_settings(self):
        self.settings.parent.mkdir()
        self.settings.write_text('{"model": "keep", "env": {"OTHER": "1", "HTTP_PROXY": "old"}}')

    def assert_settings_untouched(self):
        self.assertEqual(json.loads(self.settings.read_text())["env"], {"OTHER": "1", "HTTP_PROXY": "old"})
        self.assertEqual([p.name for p in self.settings.parent.iterdir()], ["settings.json"])

    def write_old_service(self, label, pid=None):
        """Write the plist of an earlier install, and register a placeholder process or the given PID as running."""
        if label == self.CORE:
            argv = ["/usr/local/bin/mihomo", "-d", str(self.config.parent), "-f", str(self.config)]
        else:
            argv = [str(self.apps / "Claude Route.app/Contents/MacOS/ClaudeRoute"), "--socket", str(self.config.parent / "control.sock")]
        self.agents.mkdir(parents=True, exist_ok=True)
        plist = self.agents / f"{label}.plist"
        plist.write_bytes(plistlib.dumps({"Label": label, "ProgramArguments": argv, "Marker": "OLD"}))
        self.register_service(label, pid)
        return plist

    def register_service(self, label, pid=None):
        if pid is None:
            proc = subprocess.Popen(["sleep", "60"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.children.append(proc)
            pid = proc.pid
            with (self.home / "spawned.pids").open("a") as fh:
                fh.write(f"{pid}\n")
        (self.home / f"{label}.pid").write_text(f"{pid}\n")
        return pid

    def write_old_app(self, name, identifier):
        contents = self.apps / name / "Contents"
        contents.mkdir(parents=True)
        (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": identifier}))
        (contents / "marker").write_text("OLD")
        return contents / "marker"

    def events(self):
        return (self.home / "launchctl.log").read_text().splitlines()

    def test_check_writes_nothing_and_reports_a_port_conflict(self):
        self.assertEqual(self.run_setup("check").returncode, 0)
        conflict = self.run_setup("check", NC_EXIT="0")
        self.assertEqual(conflict.returncode, 1)
        self.assertIn("conflict", conflict.stdout)
        self.assertEqual([p.name for p in self.home.iterdir()], ["bin"])

    def test_install_refuses_non_socket_control_path(self):
        self.fill_in_nodes()
        sock = self.config.parent / "control.sock"
        sock.write_text("do-not-delete")
        res = self.run_setup("install")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("not a Unix socket", res.stderr)
        self.assertEqual(sock.read_text(), "do-not-delete")

    def test_install_rejects_loaded_service_without_plist(self):
        self.fill_in_nodes()
        self.register_service(self.CORE)
        res = self.run_setup("install")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("plist is missing", res.stderr)
        # The suggested way out works.
        self.assertEqual(self.run_setup("uninstall").returncode, 0)

    def test_install_rejects_wrong_port_and_restores_previous_state(self):
        self.fill_in_nodes()
        self.config.write_text(self.config.read_text().replace("17896", str(free_port())))
        self.write_settings()
        res = self.run_setup("install")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("must use integer port 17896", res.stderr)
        self.assertFalse(self.agents.exists() or self.apps.exists())
        self.assert_settings_untouched()

    def test_install_fails_when_foreign_pid_owns_port_and_rolls_back(self):
        self.fill_in_nodes()
        self.write_settings()
        self.stub_listener(12345)
        res = self.run_setup("install")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("does not uniquely own", res.stderr)
        self.assertEqual([*self.agents.iterdir(), *self.apps.iterdir()], [])
        self.assertEqual(self.events()[-1], f"bootout {self.CORE}")
        self.assert_settings_untouched()

    def upgrade_that_cannot_pin(self, script=HERE / "setup.sh"):
        """Upgrade a running earlier install while the settings directory is read-only."""
        self.fill_in_nodes()
        plists = [self.write_old_service(self.CORE), self.write_old_service(self.MENU)]
        route = self.write_old_app("Claude Route.app", "local.claude-route")
        browser = self.write_old_app("Claude Browser.app", "local.claude-browser")
        self.write_settings()
        self.settings.parent.chmod(0o555)
        res = self.run_setup("install", script)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("Current route: REJECT", res.stdout)
        self.assert_settings_untouched()
        for plist in plists:
            self.assertEqual(plistlib.loads(plist.read_bytes())["Marker"], "OLD")
        self.assertEqual(browser.read_text(), "OLD")
        return res, route

    def test_reinstall_rollback_on_late_failure_restores_order_and_markers(self):
        res, route = self.upgrade_that_cannot_pin()
        self.assertEqual(route.read_text(), "OLD")
        self.assertNotIn("snapshots preserved", res.stderr)
        self.assertEqual(list(self.config.parent.glob(".rollback.*")), [])
        self.assertEqual(self.events()[-4:], [f"bootout {self.MENU}", f"bootout {self.CORE}",
                                              f"bootstrap {self.CORE} OLD", f"bootstrap {self.MENU} OLD"])

    def test_reinstall_rollback_skips_menu_when_route_restore_fails(self):
        # Run a copy that loses the snapshot of the menu app during the install.
        anchor = '  if [[ -d "$build_tmp/Claude Browser.app" ]]; then\n    browser_app_touched=1\n'
        text = (HERE / "setup.sh").read_text(encoding="utf-8")
        self.assertEqual(text.count(anchor), 1)
        stage = self.home / "stage"
        shutil.copytree(HERE, stage / "flclash")
        shutil.copytree(TEMPLATES, stage / "templates")
        script = stage / "flclash/setup.sh"
        script.write_text(text.replace(anchor, '  rm -rf "$rollback_dir/Claude Route.app"\n' + anchor), encoding="utf-8")

        res, _ = self.upgrade_that_cannot_pin(script)
        self.assertIn(f"skipping restart of previous {self.MENU}", res.stderr)
        self.assertIn("snapshots preserved", res.stderr)
        self.assertEqual(self.events()[-3:], [f"bootout {self.MENU}", f"bootout {self.CORE}", f"bootstrap {self.CORE} OLD"])

    def assert_uninstall_refused(self, message, **extra):
        res = self.run_setup("uninstall", **extra)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(message, res.stderr)
        self.assertNotIn("Removed the core service", res.stdout)
        self.assertTrue((self.agents / f"{self.CORE}.plist").exists())

    def test_uninstall_fails_when_service_stays_visible_after_bootout(self):
        self.write_old_service(self.CORE)
        for rc in ("0", "36"):
            self.assert_uninstall_refused("did not unload", BOOTOUT_STAYS_LOADED="1", BOOTOUT_RC=rc)

    def test_uninstall_fails_when_service_query_errors(self):
        self.write_old_service(self.CORE)
        self.assert_uninstall_refused("failed to query", PRINT_FAIL="1")

    def test_uninstall_fails_when_old_pid_still_listens(self):
        self.write_old_service(self.CORE)
        self.stub_listener((self.home / f"{self.CORE}.pid").read_text().strip())
        self.assert_uninstall_refused("still held")

    def test_uninstall_succeeds_when_bootout_reports_operation_in_progress(self):
        plist = self.write_old_service(self.CORE)
        res = self.run_setup("uninstall", BOOTOUT_RC="36")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(plist.exists())

    def test_uninstall_ignores_a_foreign_listener_when_the_core_was_not_running(self):
        # Another client took port 17896, so launchd keeps the core loaded without a process.
        plist = self.write_old_service(self.CORE, pid=0)
        self.stub_listener(12345)
        res = self.run_setup("uninstall")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(plist.exists())

    def test_pac_service_install_and_remove(self):
        refused = self.run_setup("pac-install")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("core is not running", refused.stderr)

        self.fill_in_nodes()
        self.assertEqual(self.run_setup("install").returncode, 0)
        for _ in range(2):
            done = self.run_setup("pac-install")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        pac = (self.config.parent / "claude.pac").read_text()
        self.assertIn('var MIXED_PORT = "7890";', pac)
        self.assertIn("return DEFAULT_PROXY;", pac)
        self.assertIn("127.0.0.1:17896", pac)

        # Removing the PAC file while macOS uses it would send Claude Desktop out directly.
        self.assertIn("pac-remove", self.run_setup("uninstall").stderr)
        self.set_system_pac("http://127.0.0.1:10000/pac")
        self.assertIn("still uses", self.run_setup("pac-remove").stderr)
        self.assertTrue((self.config.parent / "claude.pac").exists())
        self.set_system_pac("")
        self.assertEqual(self.run_setup("pac-remove").returncode, 0)
        self.assertFalse((self.agents / "local.claude-egress.pac.plist").exists())
        self.assertEqual(self.run_setup("uninstall").returncode, 0)

    def test_install_switch_and_uninstall(self):
        self.fill_in_nodes()
        self.write_settings()
        for _ in range(2):
            done = self.run_setup("install")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("owns 127.0.0.1:17896", done.stdout)
            self.assertIn("Current route: REJECT", done.stdout)
        pinned = json.loads(self.settings.read_text())
        self.assertEqual((pinned["model"], pinned["env"]["OTHER"]), ("keep", "1"))
        self.assertEqual(pinned["env"]["HTTP_PROXY"], "http://127.0.0.1:17896")
        backups = list(self.settings.parent.glob("*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertIn('"old"', backups[0].read_text())

        app = self.apps / "Claude Route.app/Contents/MacOS/ClaudeRoute"

        def route(*args):
            return subprocess.run([app, "--socket", self.config.parent / "control.sock", *args],
                                  capture_output=True, text=True)

        self.assertEqual(route("--select", "DIRECT").returncode, 1)
        self.assertEqual(route("--select", "🔒 Anthropic").stdout.strip(), "🔒 Anthropic")
        self.assertEqual(route("--status").stdout.strip(), "🔒 Anthropic")

        self.assertEqual(self.run_setup("uninstall").returncode, 0)
        self.assertFalse(app.exists())
        self.assertTrue(self.config.exists())

        # A reinstall keeps the nodes and the last selected route.
        again = self.run_setup("install")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("Current route: 🔒 Anthropic", again.stdout)
        self.assertEqual(route("--select", "REJECT").stdout.strip(), "REJECT")


class PacSetup(unittest.TestCase):
    """PAC lifecycle with synthetic system settings, launchd and readiness."""

    PAC = "local.claude-egress.pac"
    CORE = "local.claude-egress.core"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.env = {"HOME": str(self.home), "PATH": f"{self.bin}:{os.environ['PATH']}"}
        self.state = self.home / ".config/claude-egress"
        self.state.mkdir(parents=True)
        self.agents = self.home / "Library/LaunchAgents"
        self.agents.mkdir(parents=True)
        self.pac_file = self.state / "claude.pac"
        self.server = self.state / "pac_server.py"
        self.plist = self.agents / f"{self.PAC}.plist"
        self.loaded = self.home / "loaded"
        self.events = self.home / "service-events"
        self.stub("scutil", "printf '<dictionary> {\n}\n'\n")
        self.stub("networksetup", "echo 'An asterisk (*) denotes that a network service is disabled.'\n")
        self.stub("nc", "exit 1\n")
        self.stub("launchctl", """
case "$1" in
  print) [ -f "$HOME/loaded" ] && exit 0; exit 113 ;;
  bootout)
    if [ "${HOLD_BOOTOUT:-}" = 1 ] && [ ! -e "$HOME/bootout-entered" ]; then
      touch "$HOME/bootout-entered"
      while [ ! -e "$HOME/resume-bootout" ]; do sleep 0.02; done
    fi
    echo "bootout $2" >> "$HOME/service-events"
    rm -f "$HOME/loaded"
    ;;
  bootstrap)
    if grep -q '<string>OLD</string>' "$3"; then
      echo 'bootstrap OLD' >> "$HOME/service-events"
      echo OLD > "$HOME/loaded"
    else
      echo 'bootstrap new' >> "$HOME/service-events"
      if [ "${FAIL_BOOTSTRAP:-}" = 1 ] && [ ! -e "$HOME/bootstrap-failed" ]; then
        touch "$HOME/bootstrap-failed"
        exit 1
      fi
      echo new > "$HOME/loaded"
      if [ "${INTERRUPT_INSTALL:-}" = 1 ]; then kill -TERM "$PPID"; fi
    fi
    ;;
esac
""")
        self.stub("curl", """
for url; do :; done
[ "$url" = 'http://127.0.0.1:10000/pac' ] || exit 94
[ -f "$HOME/loaded" ] || exit 1
if [ "${FAIL_READY:-}" = 1 ] && grep -qx new "$HOME/loaded"; then exit 22; fi
cat "$HOME/.config/claude-egress/claude.pac"
""")

    def stub(self, command, body):
        path = self.bin / command
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)

    def prior_install(self):
        self.pac_file.write_bytes(b"old PAC bytes\n")
        self.server.write_bytes(b"old server bytes\n")
        self.plist.write_bytes(plistlib.dumps({
            "Label": self.PAC,
            "ProgramArguments": ["/usr/bin/python3", str(self.server)],
            "Marker": "OLD",
        }))
        self.loaded.write_text("OLD\n")
        return [path.read_bytes() for path in (self.pac_file, self.server, self.plist)]

    def setup_command(self, action, **extra_env):
        return subprocess.run(["/bin/bash", str(HERE / "setup.sh"), action],
                              env={**os.environ, **self.env, **extra_env}, capture_output=True, text=True, timeout=30)

    def install(self, *ports, **extra_env):
        call = shlex.join(["pac_install", *ports])
        return run_functions("setup.sh", f"core_ready() {{ :; }}\nsleep() {{ :; }}\n{call}",
                             self.home, extra_env={**self.env, **extra_env})

    def test_pac_remove_keeps_installation_when_scutil_is_unverifiable(self):
        before = self.prior_install()
        for response in ("exit 1", "exit 0", "echo 'unexpected proxy output'"):
            with self.subTest(response=response):
                self.stub("scutil", response + "\n")
                result = self.setup_command("pac-remove")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("could not verify", result.stderr)
                self.assertEqual([path.read_bytes() for path in (self.pac_file, self.server, self.plist)], before)
                self.assertFalse(self.events.exists())
                self.assertEqual(self.loaded.read_text(), "OLD\n")

    def test_uninstall_refuses_local_pac_even_without_its_plist(self):
        self.prior_install()
        self.plist.unlink()
        for pac_path in ("/pac", "/claude.pac"):
            with self.subTest(pac_path=pac_path):
                self.stub("scutil", f"""
printf '<dictionary> {{\n  ProxyAutoConfigEnable : 1\n  ProxyAutoConfigURLString : http://127.0.0.1:10000{pac_path}\n}}\n'
""")
                result = self.setup_command("uninstall")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("still uses", result.stderr)
                self.assertTrue(self.pac_file.exists())
                self.assertFalse(self.events.exists())

    def test_teardown_refuses_when_networksetup_is_missing(self):
        before = self.prior_install()
        (self.bin / "networksetup").unlink()
        path = f"{self.bin}:/usr/bin:/bin"
        core_plist = self.agents / f"{self.CORE}.plist"
        config = self.state / "egress.yaml"
        core_plist.write_bytes(plistlib.dumps({
            "Label": self.CORE,
            "ProgramArguments": ["/usr/local/bin/mihomo", "-d", str(self.state), "-f", str(config)],
        }))
        core_before = core_plist.read_bytes()
        for action in ("pac-remove", "uninstall"):
            with self.subTest(action=action):
                if action == "uninstall":
                    self.plist.unlink(missing_ok=True)  # Otherwise the managed plist alone blocks uninstall.
                result = self.setup_command(action, PATH=path)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("could not verify", result.stderr)
                self.assertEqual([self.pac_file.read_bytes(), self.server.read_bytes()], before[:2])
                self.assertEqual(self.loaded.read_text(), "OLD\n")
                self.assertFalse(self.events.exists())
                self.assertEqual(core_plist.read_bytes(), core_before)
                self.assertFalse((self.state / ".pac.lock").exists())
                if action == "pac-remove":
                    self.assertEqual(self.plist.read_bytes(), before[2])

    def test_pac_remove_checks_secondary_service_and_query_errors(self):
        self.prior_install()
        for output, reason in (
            ("printf 'URL: http://localhost:10000/claude.pac\nEnabled: Yes\n'", "still uses"),
            ("exit 1", "could not verify"),
        ):
            with self.subTest(reason=reason):
                self.stub("networksetup", """
case "$1:$2" in
  -listallnetworkservices:) printf 'An asterisk (*) denotes that a network service is disabled.\nWi-Fi\n*USB Ethernet\n' ;;
  -getautoproxyurl:Wi-Fi) printf 'URL: (null)\nEnabled: No\n' ;;
  '-getautoproxyurl:USB Ethernet') """ + output + """ ;;
  *) exit 2 ;;
esac
""")
                result = self.setup_command("pac-remove")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertTrue(self.pac_file.exists())
                self.assertFalse(self.events.exists())

    def test_pac_remove_accepts_a_disabled_saved_pac(self):
        self.prior_install()
        self.stub("networksetup", """
case "$1" in
  -listallnetworkservices) printf 'An asterisk (*) denotes that a network service is disabled.\nWi-Fi\n' ;;
  -getautoproxyurl) printf 'URL: http://localhost:10000/claude.pac\nEnabled: No\n' ;;
esac
""")
        result = self.setup_command("pac-remove")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.loaded.exists())
        self.assertFalse(any(path.exists() for path in (self.pac_file, self.server, self.plist)))

    def test_pac_install_refuses_symlinks_without_replacing_their_targets(self):
        target = self.home / "user-file"
        target.write_bytes(b"keep these bytes")
        for path in (self.pac_file, self.server, self.plist):
            with self.subTest(path=path.name):
                path.symlink_to(target)
                result = self.install()
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("symlink", result.stderr)
                self.assertTrue(path.is_symlink())
                self.assertEqual(target.read_bytes(), b"keep these bytes")
                self.assertFalse(self.events.exists())
                path.unlink()

    def test_failed_reinstall_restores_previous_pac_files_and_service(self):
        for failure in ("FAIL_BOOTSTRAP", "FAIL_READY", "INTERRUPT_INSTALL"):
            with self.subTest(failure=failure):
                before = self.prior_install()
                self.events.unlink(missing_ok=True)
                result = self.install("7893", **{failure: "1"})
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("PAC rollback restored", result.stderr)
                self.assertEqual([path.read_bytes() for path in (self.pac_file, self.server, self.plist)], before)
                self.assertEqual(self.loaded.read_text(), "OLD\n")
                self.assertEqual(self.events.read_text().splitlines()[-3], "bootstrap new")
                self.assertEqual(self.events.read_text().splitlines()[-1], "bootstrap OLD")
                self.assertFalse(list(self.state.glob(".pac-install.*")) or list(self.agents.glob(".pac-install.*")))
                self.assertFalse((self.state / ".pac.lock").exists())

    def test_pac_lifecycle_rejects_overlapping_operations(self):
        result = self.install("7893")
        self.assertEqual(result.returncode, 0, result.stderr)
        paths = (self.pac_file, self.server, self.plist)
        installed = [path.read_bytes() for path in paths]
        service_events = self.events.read_text()
        lock = self.state / ".pac.lock"
        entered = self.home / "bootout-entered"
        resume = self.home / "resume-bootout"

        with ThreadPoolExecutor(max_workers=2) as workers:
            failing = workers.submit(self.install, "7894", HOLD_BOOTOUT="1", FAIL_BOOTSTRAP="1")
            try:
                deadline = time.monotonic() + 5
                while not entered.exists() and not failing.done() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(entered.exists(), "reinstall did not reach bootout")
                for action in ("pac-install", "pac-remove", "uninstall"):
                    with self.subTest(action=action):
                        if action == "pac-install":
                            contender = workers.submit(self.install, "7895")
                        else:
                            contender = workers.submit(self.setup_command, action)
                        blocked = contender.result(timeout=3)
                        self.assertEqual(blocked.returncode, 1, blocked.stderr)
                        self.assertIn("another PAC setup operation is already in progress", blocked.stderr)
                        self.assertTrue(lock.is_dir())
                        self.assertEqual(self.events.read_text(), service_events)
                        self.assertEqual([path.read_bytes() for path in paths], installed)
            finally:
                resume.touch()
            failed = failing.result(timeout=5)

        self.assertEqual(failed.returncode, 1, failed.stderr)
        self.assertIn("PAC rollback restored", failed.stderr)
        self.assertEqual([path.read_bytes() for path in paths], installed)
        self.assertEqual(self.loaded.read_text(), "new\n")
        self.assertFalse(lock.exists())
        result = self.setup_command("pac-remove")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(lock.exists())

    def test_pac_install_serves_default_and_custom_mixed_ports_on_canonical_url(self):
        evaluate = """
const vm = require('node:vm');
const context = vm.createContext({});
vm.runInContext(require('node:fs').readFileSync(process.argv[1], 'utf8'), context);
console.log(vm.runInContext('JSON.stringify([' +
  'FindProxyForURL("https://localhost/", "localhost"),' +
  'FindProxyForURL("https://127.0.0.1/", "127.0.0.1"),' +
  'FindProxyForURL("https://10.0.0.1/", "10.0.0.1"),' +
  'FindProxyForURL("https://claude.ai/", "claude.ai"),' +
  'FindProxyForURL("https://api.anthropic.com/", "api.anthropic.com"),' +
  'FindProxyForURL("https://example.com/", "example.com")])', context));
"""
        for args, port in (((), 7890), (("7893",), 7893)):
            with self.subTest(port=port):
                result = self.install(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("http://127.0.0.1:10000/pac", result.stdout)
                self.assertIn(f"mixed port {port}", result.stdout)
                self.assertEqual(self.loaded.read_text(), "new\n")
                self.assertEqual(plistlib.loads(self.plist.read_bytes())["Label"], self.PAC)
                proc = subprocess.run(["node", "-e", evaluate, str(self.pac_file)],
                                      capture_output=True, text=True, timeout=5)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(proc.stdout), [
                    "DIRECT", "DIRECT", "DIRECT",
                    "PROXY 127.0.0.1:17896", "PROXY 127.0.0.1:17896",
                    f"PROXY 127.0.0.1:{port}; SOCKS5 127.0.0.1:{port}; DIRECT",
                ])

    def test_pac_install_rejects_invalid_and_reserved_mixed_ports(self):
        before = self.prior_install()
        for args in (("",), ("0",), ("07890",), ("7.89",), ("65536",), ("10000",), ("17896",), ("7890", "7893")):
            with self.subTest(args=args):
                result = self.install(*args)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse(self.events.exists())
                self.assertEqual([path.read_bytes() for path in (self.pac_file, self.server, self.plist)], before)


class PacServer(unittest.TestCase):
    def test_refuses_unsafe_pac_inputs_before_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            dir_path = Path(tmp)
            script = shutil.copyfile(HERE / "pac_server.py", dir_path / "pac_server.py")
            pac = dir_path / "claude.pac"
            target = dir_path / "target.pac"
            target.write_bytes(b"PAC")
            for create in (lambda: pac.symlink_to(target), lambda: os.mkfifo(pac), pac.mkdir):
                with self.subTest(create=create):
                    create()
                    result = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=4)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Unable to read claude.pac", result.stderr)
                    if pac.is_dir() and not pac.is_symlink():
                        pac.rmdir()
                    else:
                        pac.unlink()

    def test_serves_only_the_pac_file_to_its_own_address(self):
        spec = importlib.util.spec_from_file_location("pac_server", HERE / "pac_server.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        server = module.make_server(b"PAC", ("127.0.0.1", 0))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]

        def get(path, host):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", path, headers={"Host": host})
            reply = conn.getresponse()
            body = reply.read()
            conn.close()
            return reply.status, reply.getheader("Content-Type"), body

        own = f"127.0.0.1:{port}"
        self.assertEqual(get("/pac", own), (200, "application/x-ns-proxy-autoconfig", b"PAC"))
        self.assertEqual(get("/claude.pac", own), (200, "application/x-ns-proxy-autoconfig", b"PAC"))
        self.assertEqual(get("/other.pac", own)[0], 404)
        self.assertEqual(get("/pac", "rebound.example")[0], 404)


class Firewall(unittest.TestCase):
    def run_script(self, body):
        with tempfile.TemporaryDirectory() as home:
            return run_functions("killswitch.sh", body, home, shell="/bin/sh")

    def status(self, info, root_rules, anchor_rules, parent_rules="", fail=""):
        """Run status_check against canned pfctl output. The pfctl arguments in fail return an error."""
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in (("info", info), ("root", root_rules), ("parent", parent_rules), ("anchor", anchor_rules)):
                (Path(tmp) / name).write_text(text + "\n", encoding="utf-8")
            return self.run_script(
                "pfctl() {\n"
                f"  [ \"$*\" != '{fail}' ] || return 1\n"
                "  case \"$*\" in\n"
                f"    '-s info') cat '{tmp}/info' ;;\n"
                f"    '-s rules') cat '{tmp}/root' ;;\n"
                f"    '-a com.apple -s rules') cat '{tmp}/parent' ;;\n"
                f"    '-a com.apple/250.ClaudeEgress -s rules') cat '{tmp}/anchor' ;;\n"
                "    *) return 1 ;;\n"
                "  esac\n"
                "}\n"
                "status_check"
            )

    def test_status_fails_when_pf_disabled_or_anchor_unreachable(self):
        on, root = "Status: Enabled for 0 days 00:10:00", 'anchor "com.apple/*" all'
        block = "block return out quick from any to <claude>"
        passes = [f"pass out quick on utun{i} from any to <claude> flags S/SA keep state" for i in range(32)]
        rules = "\n".join([*passes, block])

        for root_rules, parent_rules in (
            (root, ""),
            ('scrub-anchor "com.apple/*" all fragment reassemble\nanchor "com.apple/*" all', ""),
            ('anchor "/com.apple/*" all', ""),
            ('anchor "com.apple" all', 'anchor "250.ClaudeEgress" all'),
            ('anchor "com.apple" all', 'anchor "/com.apple/250.ClaudeEgress" all'),
        ):
            with self.subTest(root=root_rules, parent=parent_rules):
                res = self.status(on, root_rules, rules, parent_rules)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertIn(block, res.stdout)

        for label, anchor_rules in {
            "missing interface": "\n".join([*passes[:31], block]),
            "duplicate instead of utun31": "\n".join([*passes[:31], passes[0], block]),
            "only utun0": "\n".join([passes[0], block]),
            "passes only IPv4": "\n".join([*(p.replace(" from any", " inet from any") for p in passes), block]),
            "passes everything": f"pass out quick all flags S/SA keep state\n{block}",
            "no pass rules": block,
            "no block rule": "\n".join(passes),
            "blocks only IPv4": rules.replace(block, "block return out quick inet from any to <claude>"),
            "blocks without quick": rules.replace(block, "block return out from any to <claude>\npass out all"),
            "blocks inbound": rules.replace(block, "block return in quick from any to <claude>"),
            "blocks another table": rules.replace(block, block.replace("<claude>", "<other>")),
            "extra rule at the end": f"{rules}\npass out all",
            "block rule first": "\n".join([block, *passes]),
            "empty": "",
        }.items():
            with self.subTest(anchor=label):
                self.assertNotEqual(self.status(on, root, anchor_rules).returncode, 0)

        for info, root_rules, parent_rules in (
            ("Status: Disabled", root, ""),
            ("", root, ""),
            (on, "pass all", ""),
            (on, '# anchor "com.apple/*" all', ""),
            (on, 'anchor "com.apple/*" in all', ""),
            (on, 'pass out quick all\nanchor "com.apple/*" all', ""),
            (on, 'anchor "com.apple" all', ""),
            (on, 'anchor "com.apple" all', 'anchor "com.apple/250.ClaudeEgress" all'),
            (on, 'anchor "com.apple" all', 'pass out quick all\nanchor "250.ClaudeEgress" all'),
        ):
            with self.subTest(info=info, root=root_rules, parent=parent_rules):
                self.assertNotEqual(self.status(info, root_rules, rules, parent_rules).returncode, 0)

        for fail in ("-s info", "-s rules", "-a com.apple/250.ClaudeEgress -s rules"):
            with self.subTest(fail=fail):
                self.assertNotEqual(self.status(on, root, rules, fail=fail).returncode, 0)

    @unittest.skipUnless(MAC, "needs macOS")
    def test_rules_and_daemon_are_valid(self):
        rules = self.run_script("rules").stdout
        for cidr in ("160.79.104.0/23", "153.61.224.0/22", "2607:6bc0::/48"):
            self.assertIn(cidr, rules)
        self.assertLess(rules.index("pass out quick on { utun0 "), rules.index("block return out quick"))
        with tempfile.NamedTemporaryFile("w") as f:
            f.write(rules)
            f.flush()
            parsed = subprocess.run(["/sbin/pfctl", "-nf", f.name], capture_output=True, text=True)
        self.assertEqual(parsed.returncode, 0, parsed.stderr)
        daemon = subprocess.run(["plutil", "-lint", "-"], input=self.run_script("daemon").stdout, capture_output=True, text=True)
        self.assertEqual(daemon.returncode, 0, daemon.stdout)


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

    def _run_chrome_stun(self, restricted, stun_port):
        seen = []
        done = threading.Event()
        ice_states = []
        errors = []
        page = (
            "<script>"
            f"const p=new RTCPeerConnection({{iceServers:[{{urls:'stun:127.0.0.1:{stun_port}'}}]}});"
            "p.onicegatheringstatechange=()=>{if(p.iceGatheringState==='complete')fetch('/ice-status?state=complete');};"
            "p.onicecandidateerror=(e)=>{fetch('/ice-status?state=err-'+e.errorCode);};"
            "p.createDataChannel('x');"
            "p.createOffer().then(o=>p.setLocalDescription(o)).catch(()=>fetch('/ice-status?state=offer-error'));"
            "</script>"
        ).encode()

        def record_ice(line):
            ice_states.append(line)
            if "state=complete" in line:
                done.set()
            elif "state=err-" in line or "offer-error" in line:
                errors.append(line)

        if restricted:
            proxy = socket.create_server(("127.0.0.1", 0))
            listen_port = proxy.getsockname()[1]

            def serve():
                while True:
                    try:
                        conn, _ = proxy.accept()
                    except OSError:
                        return
                    with conn:
                        conn.settimeout(3)
                        try:
                            line = conn.recv(4000).split(b"\r\n")[0].decode()
                            seen.append(line)
                            if "/ice-status" in line:
                                record_ice(line)
                            conn.sendall(
                                b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n"
                                b"Content-Length: %d\r\n\r\n%s" % (len(page), page)
                            )
                        except OSError:
                            pass

            threading.Thread(target=serve, daemon=True).start()
            profile = Path(tempfile.mkdtemp(prefix="egress-"))
            self.browser.prepare(profile)
            flags = [f.replace("17896", str(listen_port)) for f in self.browser.FLAGS]
            url = "http://leak-check.invalid/"
            close_srv = proxy.close
        else:
            class Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    seen.append(self.path)
                    if "/ice-status" in self.path:
                        record_ice(self.path)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(page)))
                    self.end_headers()
                    self.wfile.write(page)

                def log_message(self, format, *args):
                    pass

            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            profile = Path(tempfile.mkdtemp(prefix="egress-ctrl-"))
            flags = ["--no-first-run", "--no-default-browser-check"]
            url = f"http://127.0.0.1:{srv.server_address[1]}/"
            close_srv = lambda: (srv.shutdown(), srv.server_close())

        stun = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        stun.bind(("127.0.0.1", stun_port))
        stun.settimeout(0.2)
        packets = 0
        chrome = subprocess.Popen(
            [self.browser.CHROME, f"--user-data-dir={profile}", *flags, "--headless=new", "--use-mock-keychain", url],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and not done.is_set():
                try:
                    stun.recvfrom(2000)
                    packets += 1
                except OSError:
                    pass
        finally:
            chrome.terminate()
            try:
                chrome.wait(10)
            except subprocess.TimeoutExpired:
                chrome.kill()
                chrome.wait(10)
            close_srv()
            stun.close()
            shutil.rmtree(profile, ignore_errors=True)
        return seen, ice_states, errors, done.is_set(), packets

    @unittest.skipUnless(MAC and os.path.exists("/Applications/Google Chrome.app"), "needs Chrome")
    def test_chrome_uses_only_the_proxy(self):
        """Fails on any direct STUN packet. Without a working control run or a finished ICE run, the result is unverified."""
        _, ice, _, _, packets = self._run_chrome_stun(restricted=False, stun_port=free_udp_port())
        if packets == 0:
            self.skipTest(f"UNVERIFIED: unrestricted Chrome sent no STUN packets (ice={ice})")

        seen, ice, errors, completed, packets = self._run_chrome_stun(restricted=True, stun_port=free_udp_port())
        self.assertEqual(packets, 0, f"restricted Chrome sent {packets} STUN packets (ice={ice})")
        if not seen or not completed or errors:
            self.skipTest(f"UNVERIFIED: restricted Chrome did not finish ICE (seen={seen}, ice={ice}, errors={errors})")
        self.assertTrue(any("leak-check.invalid" in line for line in seen), seen)


if __name__ == "__main__":
    unittest.main()
