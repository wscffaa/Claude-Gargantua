#!/usr/bin/env python3
"""Serve http://127.0.0.1:10000/pac for FlClash, which has no PAC server of its own.

Installed by setup.sh pac-install next to claude.pac, and run by launchd.
Contributed by @lucasmen9527.
"""
import http.server
import os
import stat
import sys
from pathlib import Path

ADDRESS = ("127.0.0.1", 10000)
MAX_PAC_BYTES = 256 * 1024


def read_pac(path):
    # NONBLOCK also lets fstat reject a FIFO without waiting for a writer.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_PAC_BYTES:
            raise ValueError("expected a non-empty regular PAC file within the size limit")
        content = file.read(MAX_PAC_BYTES + 1)
        if not 0 < len(content) <= MAX_PAC_BYTES:
            raise ValueError("PAC file changed size while being read")
        return content


def make_server(pac, address=ADDRESS):
    class Handler(http.server.BaseHTTPRequestHandler):
        timeout = 4

        def do_GET(self):
            # The Host check keeps web pages from reaching this server through DNS rebinding.
            port = self.server.server_address[1]
            hosts = (f"{address[0]}:{port}", f"localhost:{port}")
            if self.path not in ("/pac", "/claude.pac") or self.headers.get("Host") not in hosts:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ns-proxy-autoconfig")
            self.send_header("Content-Length", str(len(pac)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(pac)

        do_HEAD = do_GET

        def log_message(self, *args):
            pass

    return http.server.ThreadingHTTPServer(address, Handler)


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("Usage: pac_server.py")
    try:
        content = read_pac(Path(__file__).with_name("claude.pac"))
    except (OSError, ValueError) as exc:
        sys.exit(f"Unable to read claude.pac: {exc}")
    make_server(content).serve_forever()
