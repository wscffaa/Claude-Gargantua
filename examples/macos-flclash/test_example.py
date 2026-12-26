"""Offline tests with synthetic nodes. Needs node. Routing tests also need mihomo.

Everything runs in a temporary directory on loopback. No request leaves the machine.
"""
import http.client
import json
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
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


if __name__ == "__main__":
    unittest.main()
