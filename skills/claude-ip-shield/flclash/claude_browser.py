#!/usr/bin/env python3
"""Open Claude in a separate Chrome profile that can only use 127.0.0.1:17896.

The profile keeps its own cookies. If the dedicated core is down, pages fail to load.
Usage: claude_browser.py [URL]
"""
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE = Path.home() / "Library/Application Support/Claude Egress Chrome"
FLAGS = [
    "--proxy-server=http://127.0.0.1:17896",
    # Local lookups fail, so host names can only be resolved by the proxy.
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1",
    "--disable-quic", "--dns-prefetch-disable", "--disable-background-networking",
    "--disable-background-mode", "--disable-extensions", "--disable-sync",
    "--no-first-run", "--no-default-browser-check",
]


def preferences(current):
    """Keep existing preferences and stop WebRTC from sending UDP around the proxy."""
    result = dict(current)
    result["webrtc"] = {**current.get("webrtc", {}), "ip_handling_policy": "disable_non_proxied_udp"}
    result["net"] = {**current.get("net", {}), "network_prediction_options": 2}
    return result


def running(profile):
    """Chrome records its owner as a HOST-PID symlink."""
    try:
        os.kill(int(os.readlink(profile / "SingletonLock").rsplit("-", 1)[1]), 0)
        return True
    except (OSError, ValueError, IndexError):
        return False


def prepare(profile):
    folder = profile / "Default"
    folder.mkdir(parents=True, exist_ok=True)
    profile.chmod(0o700)
    path = folder / "Preferences"
    current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    draft = folder / "Preferences.claude-egress"
    draft.write_text(json.dumps(preferences(current)), encoding="utf-8")
    draft.chmod(0o600)
    draft.replace(path)


def main():
    url = sys.argv[1] if len(sys.argv) > 1 else "https://claude.ai/"
    if len(sys.argv) > 2 or not url.startswith("https://"):
        sys.exit("Usage: claude_browser.py [https://URL]")
    if not os.access(CHROME, os.X_OK):
        sys.exit("Google Chrome was not found in /Applications")
    try:
        socket.create_connection(("127.0.0.1", 17896), 2).close()
    except OSError:
        sys.exit("Nothing is listening on 127.0.0.1:17896. Start the dedicated core first.")
    # Chrome owns Preferences while it runs, so only write them before a cold start.
    if not running(PROFILE):
        prepare(PROFILE)
    subprocess.Popen([CHROME, f"--user-data-dir={PROFILE}", *FLAGS, "--new-window", url],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


if __name__ == "__main__":
    main()
