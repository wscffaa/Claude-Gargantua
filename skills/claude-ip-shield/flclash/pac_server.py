#!/usr/bin/env python3
"""Serve the Claude PAC file on 127.0.0.1:10000 for FlClash, which has no PAC server of its own.

Installed by setup.sh pac-install next to claude.pac, and run by launchd.
Contributed by @lucasmen9527.
"""
import http.server
import sys
from pathlib import Path

ADDRESS = ("127.0.0.1", 10000)


def make_server(pac, address=ADDRESS):
    class Handler(http.server.BaseHTTPRequestHandler):
        timeout = 4

        def do_GET(self):
            # The Host check keeps web pages from reaching this server through DNS rebinding.
            host = f"{address[0]}:{self.server.server_address[1]}"
            if self.path != "/pac" or self.headers.get("Host") != host:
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
    make_server(Path(__file__).with_name("claude.pac").read_bytes()).serve_forever()
