#!/usr/bin/env bash
set -euo pipefail

# Read-only audit script for claude-ip-shield (macOS: Clash Party or FlClash Layer 1 + Layer 2 + Layer 3 + Layer 4).
# Performs zero writes to host configuration or system state and never uses sudo.

CLIENT_MODE="auto"
DESKTOP_PATH="auto"
PORT=17896
PAC_PORT=10000
PAC_URL=""
PAC_FILE=""
JSON_OUTPUT=0
OFFLINE=0
SETTINGS_PATH="${HOME}/.claude/settings.json"
LULU_PLIST_PATH="/Library/Objective-See/LuLu/preferences.plist"
LULU_RULES_PATH="/Library/Objective-See/LuLu/rules.plist"
LULU_RULES_EXPLICIT=0
FLCLASH_CORE_PLIST_PATH="${AUDIT_FLCLASH_CORE_PLIST:-${HOME}/Library/LaunchAgents/local.claude-egress.core.plist}"
FLCLASH_PAC_PLIST_PATH="${AUDIT_FLCLASH_PAC_PLIST:-${HOME}/Library/LaunchAgents/local.claude-egress.pac.plist}"
CLAUDE_LOG_PATH="${HOME}/Library/Logs/Claude/main.log"
CLAUDE_VERSIONS_DIR="${AUDIT_CLAUDE_VERSIONS_DIR:-${HOME}/.local/share/claude/versions}"
HOSTS_FILE="${AUDIT_HOSTS_FILE:-/etc/hosts}"

APPS_DIR="${AUDIT_APPS_DIR:-/Applications}"
CURL_CMD="${AUDIT_CURL_CMD:-curl}"
SYSTEM_NAME="$(/usr/bin/uname -s)"
NETSTAT_ARGS=(-ant)
if [[ "$SYSTEM_NAME" == Darwin ]]; then
  NETSTAT_CMD="${AUDIT_NETSTAT_CMD:-/usr/sbin/netstat}"
  NETSTAT_ARGS=(-an -p tcp)
  SCUTIL_CMD="${AUDIT_SCUTIL_CMD:-/usr/sbin/scutil}"
  PLUGINKIT_CMD="${AUDIT_PLUGINKIT_CMD:-/usr/bin/pluginkit}"
else
  NETSTAT_CMD="${AUDIT_NETSTAT_CMD:-netstat}"
  SCUTIL_CMD="${AUDIT_SCUTIL_CMD:-}"
  PLUGINKIT_CMD="${AUDIT_PLUGINKIT_CMD:-}"
fi
PS_CMD="${AUDIT_PS_CMD:-/bin/ps}"

usage() {
  cat <<'EOF'
Usage: audit_claude_ip.sh [OPTIONS]

Pure read-only audit for four-layer macOS Claude egress shielding
(Layer 1: Clash Party or FlClash on 127.0.0.1:17896; Layer 2: ~/.claude/settings.json;
Layer 3: LuLu v4.6+ passive mode or pf rules; Layer 4: read-only audit).

Options:
  --help, -h             Show this help message and exit 0
  --json                 Emit compact structured JSON report
  --offline              Skip live curl network probes and live PAC fetch
  --client <mode>        Layer 1 client mode: auto|clash-party|flclash (default: auto)
  --desktop-path <path>  How Claude Desktop reaches the port with FlClash: auto|tun|pac (default: auto,
                         which selects pac if the managed plist exists or macOS uses the local PAC port)
  --port <port>          Dedicated localhost proxy port (default: 17896, decimal 1..65535)
  --pac-port <port>      Local PAC port (default: 10000, decimal 1..65535)
  --pac-url <url>        Local PAC URL override (default: http://127.0.0.1:<pac-port>/pac)
  --pac-file <path>      Audit a local PAC file directly (works in --offline mode too)
  --settings <path>      Path to Claude settings.json (default: ~/.claude/settings.json)
  --lulu-plist <path>    Path to LuLu preferences plist (default: /Library/Objective-See/LuLu/preferences.plist)
  --lulu-rules <path>    Path to LuLu NSKeyedArchiver rules plist (default: active profile or /Library/Objective-See/LuLu/rules.plist)
  --flclash-core-plist <path>
                         Path to FlClash dedicated core LaunchAgent plist (default: ~/Library/LaunchAgents/local.claude-egress.core.plist)
  --claude-log <path>    Path to Claude Desktop main.log (default: ~/Library/Logs/Claude/main.log)
  --claude-versions-dir <path>
                         Path to Claude Code versions directory (default: ~/.local/share/claude/versions)
  --hosts-file <path>    Path to hosts file to audit (default: /etc/hosts; env AUDIT_HOSTS_FILE)

Local privacy inputs:
  AUDIT_APPS_DIR         Application directory (default: /Applications)
  AUDIT_SENTRY_DIR       Sentry directory (default: ~/Library/Application Support/Claude/sentry)

Examples:
  ./audit_claude_ip.sh
  ./audit_claude_ip.sh --client flclash --offline --json
  ./audit_claude_ip.sh --offline --json
  ./audit_claude_ip.sh --offline --pac-file ./templates/clash-party.pac --json
  ./audit_claude_ip.sh --port 17896 --pac-port 10000 --settings ~/.claude/settings.json

Exit codes:
  0  All required checks verified and passed (warnings/skips allowed)
  1  One or more required checks failed
  2  Invalid CLI arguments
  3  No failures detected, but one or more checks are unverified (e.g. root-owned LuLu files unreadable, or FlClash pf/relay unchecked)

JSON schema summary (--json):
  {"schemaVersion":1,"client":"clash-party|flclash|unknown","clientReason":"...","port":17896,"pacPort":10000,"offline":false,"overall":"pass|unverified|fail",
   "counts":{"pass":0,"warn":0,"unverified":0,"fail":0,"skip":0},
   "checks":[{"id":"...","status":"pass|warn|unverified|fail|skip","summary":"...","details":{}}]}
EOF
}

die_usage() {
  printf 'error: %s\n' "$1" >&2
  printf 'Run with --help for usage.\n' >&2
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --help|-h)
      usage
      exit 0
      ;;
    --json)
      JSON_OUTPUT=1
      shift
      ;;
    --offline)
      OFFLINE=1
      shift
      ;;
    --client)
      [[ $# -ge 2 ]] || die_usage "--client requires a value"
      CLIENT_MODE="$2"
      shift 2
      ;;
    --desktop-path)
      [[ $# -ge 2 ]] || die_usage "--desktop-path requires a value"
      DESKTOP_PATH="$2"
      shift 2
      ;;
    --flclash-core-plist)
      [[ $# -ge 2 ]] || die_usage "--flclash-core-plist requires a value"
      FLCLASH_CORE_PLIST_PATH="$2"
      shift 2
      ;;
    --port)
      [[ $# -ge 2 ]] || die_usage "--port requires a value"
      PORT="$2"
      shift 2
      ;;
    --pac-port)
      [[ $# -ge 2 ]] || die_usage "--pac-port requires a value"
      PAC_PORT="$2"
      shift 2
      ;;
    --pac-url)
      [[ $# -ge 2 ]] || die_usage "--pac-url requires a value"
      PAC_URL="$2"
      shift 2
      ;;
    --pac-file)
      [[ $# -ge 2 ]] || die_usage "--pac-file requires a value"
      PAC_FILE="$2"
      shift 2
      ;;
    --settings)
      [[ $# -ge 2 ]] || die_usage "--settings requires a value"
      SETTINGS_PATH="$2"
      shift 2
      ;;
    --lulu-plist)
      [[ $# -ge 2 ]] || die_usage "--lulu-plist requires a value"
      LULU_PLIST_PATH="$2"
      shift 2
      ;;
    --lulu-rules)
      [[ $# -ge 2 ]] || die_usage "--lulu-rules requires a value"
      LULU_RULES_PATH="$2"
      LULU_RULES_EXPLICIT=1
      shift 2
      ;;
    --claude-log)
      [[ $# -ge 2 ]] || die_usage "--claude-log requires a value"
      CLAUDE_LOG_PATH="$2"
      shift 2
      ;;
    --claude-versions-dir)
      [[ $# -ge 2 ]] || die_usage "--claude-versions-dir requires a value"
      CLAUDE_VERSIONS_DIR="$2"
      shift 2
      ;;
    --hosts-file)
      [[ $# -ge 2 ]] || die_usage "--hosts-file requires a value"
      HOSTS_FILE="$2"
      shift 2
      ;;
    *)
      die_usage "unknown option: $1"
      ;;
  esac
done

case "$CLIENT_MODE" in
  auto|clash-party|flclash) ;;
  *) die_usage "invalid --client value '${CLIENT_MODE}' (must be auto, clash-party, or flclash)" ;;
esac

case "$DESKTOP_PATH" in
  auto|tun|pac) ;;
  *) die_usage "invalid --desktop-path value '${DESKTOP_PATH}' (must be auto, tun, or pac)" ;;
esac

# Strict decimal validation (rejects leading zeros like 08 and >5-digit ints safely on Bash 3.2+).
if ! [[ "$PORT" =~ ^[1-9][0-9]{0,4}$ ]] || (( 10#$PORT < 1 || 10#$PORT > 65535 )); then
  die_usage "invalid --port value '${PORT}' (must be a decimal integer in 1..65535)"
fi
if ! [[ "$PAC_PORT" =~ ^[1-9][0-9]{0,4}$ ]] || (( 10#$PAC_PORT < 1 || 10#$PAC_PORT > 65535 )); then
  die_usage "invalid --pac-port value '${PAC_PORT}' (must be a decimal integer in 1..65535)"
fi
PAC_URL_EXPLICIT=0
if [[ -z "$PAC_URL" ]]; then
  PAC_URL="http://127.0.0.1:${PAC_PORT}/pac"
else
  PAC_URL_EXPLICIT=1
fi

if ! command -v python3 >/dev/null 2>&1; then
  printf 'error: python3 is required to run audit_claude_ip.sh\n' >&2
  exit 1
fi

# Capture netstat in the outer shell. On macOS it can return empty stdout when
# launched from Homebrew Python. Pass only relevant TCP ports to Python.
NETSTAT_STATUS="not_found"
NETSTAT_RC=0
NETSTAT_PORTS=""
if command -v "$NETSTAT_CMD" >/dev/null 2>&1; then
  if NETSTAT_RAW="$("$NETSTAT_CMD" "${NETSTAT_ARGS[@]}" 2>/dev/null)"; then
    if [[ "$NETSTAT_RAW" =~ [^[:space:]] ]]; then
      NETSTAT_STATUS="ok"
      NETSTAT_PORTS="$(printf '%s\n' "$NETSTAT_RAW" | /usr/bin/awk -v dedicated="$PORT" '
        $1 ~ /^tcp(4|6|46)?$/ && $6 == "LISTEN" {
          port = $4
          sub(/^.*[.:]/, "", port)
          if ($4 ~ /^127\.0\.0\.1[.:][0-9]+$/ && port == dedicated) print "dedicated"
          if (port ~ /^(789[0-3]|7897|1080|10808|10809)$/) print port
        }
      ')"
    else
      NETSTAT_STATUS="empty"
    fi
  else
    NETSTAT_RC=$?
    NETSTAT_STATUS="error"
  fi
  unset NETSTAT_RAW
fi

export AUDIT_CLIENT_MODE="$CLIENT_MODE"
export AUDIT_FLCLASH_CORE_PLIST_PATH="$FLCLASH_CORE_PLIST_PATH"
export AUDIT_DESKTOP_PATH="$DESKTOP_PATH"
export AUDIT_FLCLASH_PAC_PLIST_PATH="$FLCLASH_PAC_PLIST_PATH"
export AUDIT_PORT="$PORT"
export AUDIT_PAC_PORT="$PAC_PORT"
export AUDIT_PAC_URL="$PAC_URL"
export AUDIT_PAC_URL_EXPLICIT="$PAC_URL_EXPLICIT"
export AUDIT_PAC_FILE="$PAC_FILE"
export AUDIT_JSON="$JSON_OUTPUT"
export AUDIT_OFFLINE="$OFFLINE"
export AUDIT_SETTINGS_PATH="$SETTINGS_PATH"
export AUDIT_LULU_PLIST_PATH="$LULU_PLIST_PATH"
export AUDIT_LULU_RULES_PATH="$LULU_RULES_PATH"
export AUDIT_LULU_RULES_EXPLICIT="$LULU_RULES_EXPLICIT"
export AUDIT_CLAUDE_LOG_PATH="$CLAUDE_LOG_PATH"
export AUDIT_CLAUDE_VERSIONS_DIR_RESOLVED="$CLAUDE_VERSIONS_DIR"
export AUDIT_HOSTS_FILE_RESOLVED="$HOSTS_FILE"
export AUDIT_APPS_DIR_RESOLVED="$APPS_DIR"
export AUDIT_NETSTAT_STATUS="$NETSTAT_STATUS"
export AUDIT_NETSTAT_RC="$NETSTAT_RC"
export AUDIT_NETSTAT_PORTS="$NETSTAT_PORTS"
export AUDIT_CURL_CMD_RESOLVED="$CURL_CMD"
export AUDIT_SCUTIL_CMD_RESOLVED="$SCUTIL_CMD"
export AUDIT_PLUGINKIT_CMD_RESOLVED="$PLUGINKIT_CMD"
export AUDIT_PS_CMD_RESOLVED="$PS_CMD"

python3 - <<'PY'
import ipaddress
import json
import os
import plistlib
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
import unicodedata
import urllib.parse
from contextlib import contextmanager
from functools import lru_cache
from xml.parsers.expat import ExpatError

CLIENT_MODE = os.environ["AUDIT_CLIENT_MODE"]
FLCLASH_CORE_PLIST_PATH = os.environ["AUDIT_FLCLASH_CORE_PLIST_PATH"]
DESKTOP_PATH = os.environ["AUDIT_DESKTOP_PATH"]
FLCLASH_PAC_PLIST_PATH = os.environ["AUDIT_FLCLASH_PAC_PLIST_PATH"]
PORT = int(os.environ["AUDIT_PORT"])
PORT_STR = str(PORT)
PAC_PORT = int(os.environ["AUDIT_PAC_PORT"])
PAC_PORT_STR = str(PAC_PORT)
PAC_URL = os.environ["AUDIT_PAC_URL"]
PAC_URL_EXPLICIT = os.environ["AUDIT_PAC_URL_EXPLICIT"] == "1"
FLCLASH_PAC_LABEL = "local.claude-egress.pac"
PAC_FILE = os.environ["AUDIT_PAC_FILE"]
JSON_OUTPUT = os.environ["AUDIT_JSON"] == "1"
OFFLINE = os.environ["AUDIT_OFFLINE"] == "1"
SETTINGS_PATH = os.environ["AUDIT_SETTINGS_PATH"]
LULU_PLIST_PATH = os.environ["AUDIT_LULU_PLIST_PATH"]
LULU_RULES_PATH = os.environ["AUDIT_LULU_RULES_PATH"]
LULU_RULES_EXPLICIT = os.environ["AUDIT_LULU_RULES_EXPLICIT"] == "1"
CLAUDE_LOG_PATH = os.environ["AUDIT_CLAUDE_LOG_PATH"]
CLAUDE_VERSIONS_DIR = os.environ["AUDIT_CLAUDE_VERSIONS_DIR_RESOLVED"]
HOSTS_FILE = os.environ["AUDIT_HOSTS_FILE_RESOLVED"]
APPS_DIR = os.environ["AUDIT_APPS_DIR_RESOLVED"]
NETSTAT_STATUS = os.environ["AUDIT_NETSTAT_STATUS"]
NETSTAT_RC = int(os.environ["AUDIT_NETSTAT_RC"])
NETSTAT_PORTS = set(os.environ["AUDIT_NETSTAT_PORTS"].split())
CURL_CMD = os.environ["AUDIT_CURL_CMD_RESOLVED"]
SCUTIL_CMD = os.environ["AUDIT_SCUTIL_CMD_RESOLVED"]
PLUGINKIT_CMD = os.environ["AUDIT_PLUGINKIT_CMD_RESOLVED"]
PS_CMD = os.environ["AUDIT_PS_CMD_RESOLVED"]
SENTRY_DIR = os.environ.get("AUDIT_SENTRY_DIR") or os.path.expanduser("~/Library/Application Support/Claude/sentry")
DESKTOP_VERSION_RE = re.compile(r"[0-9]{1,10}(?:\.[0-9]{1,10}){0,3}")
MAX_PRIVACY_FILE_BYTES = 4 * 1024 * 1024
MAX_ASAR_TOC_BYTES = 16 * 1024 * 1024
MAX_PAC_BYTES = 1024 * 1024
WIDGET_ID = "com.anthropic.aibo.macOS.widget"
WIDGET_EXECUTABLE = "AiboDirectWidgetExtension"

EXPECTED_PROXY = f"http://127.0.0.1:{PORT}"
PROXY_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")
NO_PROXY_KEYS = ("NO_PROXY", "no_proxy")
PROTECTED_DOMAINS = (
    "anthropic.com",
    "claude.ai",
    "claude.com",
    "claudeusercontent.com",
    "claudemcpclient.com",
    "claudemcpcontent.com",
)
RECOMMENDED_PAC_DOMAINS = (
    "challenges.cloudflare.com",
    "arkoselabs.com",
    "datadoghq.com",
    "statsig.com",
    "statsigapi.net",
    "growthbook.io",
    "intercom.io",
    "intercom.com",
    "siftscience.com",
    "net.coffee",
    "hcaptcha.com",
    "accounts.google.com",
    "waa-pa.clients6.google.com",
    "fcmtoken.googleapis.com",
    "firebaseinstallations.googleapis.com",
    "firebaselogging.googleapis.com",
    "iid.googleapis.com",
    "device-provisioning.googleapis.com",
    "crashlyticsreports-pa.googleapis.com",
    "mcp.stripe.com",
)
CORE_HOSTS_DOMAINS = ("claude.ai", "claude.com", "anthropic.com")
RELATED_HOSTS_DOMAINS = tuple(d for d in PROTECTED_DOMAINS if d not in CORE_HOSTS_DOMAINS) + RECOMMENDED_PAC_DOMAINS
TELEMETRY_ENV_KEYS = (
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
    "DISABLE_TELEMETRY",
    "DISABLE_ERROR_REPORTING",
    "DISABLE_AUTOUPDATER",
    "DO_NOT_TRACK",
    "DISABLE_GROWTHBOOK",
    "CLAUDE_CODE_WITHHOLD_PRODUCT_EVENTS",
    "DISABLE_FEEDBACK_COMMAND",
)
NON_EMPTY_DISABLE_ENV_KEYS = (
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
    "DISABLE_TELEMETRY",
    "DISABLE_ERROR_REPORTING",
)
STANDARD_BOOLEAN_ENV_KEYS = (
    "DO_NOT_TRACK",
    "DISABLE_AUTOUPDATER",
    "DISABLE_GROWTHBOOK",
    "DISABLE_FEEDBACK_COMMAND",
)
BOOLEAN_TRUE_VALUES = ("1", "true", "yes", "on")
BOOLEAN_FALSE_VALUES = ("0", "false", "no", "off")
MAX_HOSTS_BYTES = 16 * 1024 * 1024
REMOTE_CONTROL_NOTE = (
    "claude remote-control is unavailable with CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC, "
    "CLAUDE_CODE_DISABLE_FEATURE_FLAGS, DISABLE_GROWTHBOOK, or non-Anthropic ANTHROPIC_BASE_URL"
)
BASE_URL_PRECEDENCE_NOTE = (
    "settings env overrides shell exports for CLI sessions; Claude Desktop launch environment takes precedence"
)
BASE_URL_CATEGORY_LABELS = {
    "official": "official",
    "third_party": "third-party",
    "loopback": "loopback",
    "invalid": "invalid",
    "unset": "unset",
}
SAFE_VERSION_NAME_RE = re.compile(r"^[0-9A-Za-z._-]{1,64}$")
CATCH_ALL_BYPASS_TOKENS = {"*", ".*", "com", ".com", "ai", ".ai"}
ANTHROPIC_TEAM_ID = "Q6L2SF6YDW"

DESKTOP_PAC_IDENTITIES = (
    "com.anthropic.claudefordesktop",
    "com.anthropic.claudefordesktop.helper",
)
CLAUDE_DUET_IDENTITY = "com.anthropic.aibo.macOS"
CLI_PROXY_IDENTITY = "com.anthropic.claude-code"
BLOCK_ALL_IDENTITIES = (
    "ShipIt",
    "chrome_crashpad_handler",
)
CLAUDE_APP_DIR_PREFIX = "/Applications/Claude.app"
CLAUDE_DUET_DIR_PREFIX = "/Applications/Claude Duet.app"
CLAUDE_CODE_DIR_SUFFIX = "/Library/Application Support/Claude/claude-code"
GLOBAL_RULE_KEYS = {"", "*", "global", "GLOBAL"}

LOC_RE = re.compile(r"^[A-Z]{2}$")
TLS_RE = re.compile(r"^TLSv[0-9.]+$")
WARP_RE = re.compile(r"^(off|on|plus)$")
HTTP_CODE_RE = re.compile(r"^[0-9]{3}$")

checks = []
resolved_active_rules_path = LULU_RULES_PATH
claude_duet_installed = False
SELECTED_CLIENT = "unknown"
SELECTED_CLIENT_REASON = "no_supported_client_found"
lulu_disabled_for_flclash = False


def detect_client():
    global SELECTED_CLIENT, SELECTED_CLIENT_REASON
    if CLIENT_MODE in ("clash-party", "flclash"):
        SELECTED_CLIENT = CLIENT_MODE
        SELECTED_CLIENT_REASON = "explicit_flag"
        return
    if os.path.exists(FLCLASH_CORE_PLIST_PATH):
        SELECTED_CLIENT = "flclash"
        SELECTED_CLIENT_REASON = "flclash_core_plist_present"
    elif os.path.exists(os.path.join(APPS_DIR, "Clash Party.app")):
        SELECTED_CLIENT = "clash-party"
        SELECTED_CLIENT_REASON = "clash_party_app_present"
    elif os.path.exists(os.path.join(APPS_DIR, "FlClash.app")):
        SELECTED_CLIENT = "flclash"
        SELECTED_CLIENT_REASON = "flclash_app_present"
    else:
        SELECTED_CLIENT = "unknown"
        SELECTED_CLIENT_REASON = "no_supported_client_found"


def flclash_pac_artifact_exists():
    try:
        os.lstat(FLCLASH_PAC_PLIST_PATH)
    except FileNotFoundError:
        return False
    except OSError:
        pass  # Select PAC so the unreadable artifact is reported.
    return True


@lru_cache(maxsize=1)
def flclash_uses_pac():
    if SELECTED_CLIENT != "flclash":
        return False
    if DESKTOP_PATH != "auto":
        return DESKTOP_PATH == "pac"
    if flclash_pac_artifact_exists():
        return True
    enabled, url = read_system_pac_settings() or (False, "")
    return enabled and re.match(rf"https?://(?:127\.0\.0\.1|localhost):{PAC_PORT}(?:[/?#]|$)", url, re.I) is not None


def flclash_uses_tun():
    """With a local PAC, Desktop needs the same PAC and LuLu checks as with Clash Party."""
    return SELECTED_CLIENT == "flclash" and not flclash_uses_pac()


def add_check(check_id, status, summary, details=None):
    checks.append({
        "id": check_id,
        "status": status,
        "summary": summary,
        "details": details if details is not None else {},
    })


def check_software():
    global claude_duet_installed
    detect_client()
    clash_party = os.path.exists(os.path.join(APPS_DIR, "Clash Party.app"))
    flclash = os.path.exists(os.path.join(APPS_DIR, "FlClash.app"))
    flclash_core_plist = os.path.exists(FLCLASH_CORE_PLIST_PATH)
    lulu = os.path.exists(os.path.join(APPS_DIR, "LuLu.app"))
    claude_desktop = os.path.exists(os.path.join(APPS_DIR, "Claude.app"))
    claude_duet = os.path.exists(os.path.join(APPS_DIR, "Claude Duet.app"))
    claude_cli = shutil.which("claude") is not None
    brew = shutil.which("brew") is not None
    claude_duet_installed = claude_duet

    orphaned_core_plist = flclash_core_plist and not flclash
    installed = {
        "client": SELECTED_CLIENT,
        "clientReason": SELECTED_CLIENT_REASON,
        "clashParty": clash_party,
        "flclash": flclash,
        "flclashCorePlist": flclash_core_plist,
        "orphanedFlclashCorePlist": orphaned_core_plist,
        "lulu": lulu,
        "claudeDesktop": claude_desktop,
        "claudeDuet": claude_duet,
        "claudeCodeCli": claude_cli,
        "homebrew": brew,
    }
    if SELECTED_CLIENT == "flclash":
        required = (
            ("FlClash", flclash),
            ("Claude Desktop", claude_desktop),
            ("Claude Code CLI", claude_cli),
        )
    elif SELECTED_CLIENT == "clash-party":
        required = (
            ("Clash Party", clash_party),
            ("LuLu", lulu),
            ("Claude Desktop", claude_desktop),
            ("Claude Code CLI", claude_cli),
        )
    else:
        required = (
            ("Clash Party or FlClash", clash_party or flclash),
            ("Claude Desktop", claude_desktop),
            ("Claude Code CLI", claude_cli),
        )
    missing_core = [name for name, present in required if not present]
    orphan_note = (
        "; conflict: orphaned local.claude-egress.core.plist found without FlClash.app "
        "(pass --client explicitly or remove the leftover core)"
        if orphaned_core_plist
        else ""
    )
    if not missing_core:
        add_check(
            "software",
            "pass",
            f"All core applications detected (client={SELECTED_CLIENT}, reason={SELECTED_CLIENT_REASON}){orphan_note}",
            installed,
        )
    else:
        add_check(
            "software",
            "fail",
            f"Missing core applications (client={SELECTED_CLIENT}, reason={SELECTED_CLIENT_REASON}): " + ", ".join(missing_core) + orphan_note,
            installed,
        )


def probe_loopback_tcp_listener(port, timeout=8.0):
    """Read-only loopback TCP connect probe used ONLY when netstat exits 0 with empty stdout.

    A busy Mac can take about 3 seconds to complete a loopback connect to a healthy
    listener, so a short timeout reports a false failure. A closed port is refused at once.
    """
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True, "connected"
    except OSError as exc:
        if exc.errno is not None:
            return False, f"errno_{exc.errno}"
        return False, type(exc).__name__


def check_listener():
    details = {"port": PORT, "listening": False}
    if NETSTAT_STATUS == "not_found":
        add_check("listener", "fail", "netstat command not found", {**details, "reason": "command_not_found"})
    elif NETSTAT_STATUS == "error":
        add_check("listener", "fail", f"netstat exited with code {NETSTAT_RC}",
                  {**details, "reason": "command_failed", "returncode": NETSTAT_RC})
    elif NETSTAT_STATUS == "empty":
        connected, probe_status = probe_loopback_tcp_listener(PORT)
        if connected:
            add_check(
                "listener", "pass",
                f"Dedicated loopback listener active on 127.0.0.1:{PORT} (verified via loopback TCP probe; netstat returned empty output)",
                {**details, "listening": True, "method": "tcp_connect_fallback", "netstatEmpty": True},
            )
        else:
            add_check(
                "listener", "fail",
                f"netstat returned empty output and no LISTEN socket accepted TCP connections on 127.0.0.1:{PORT}",
                {**details, "reason": "empty_output", "tcpProbe": probe_status},
            )
    elif "dedicated" in NETSTAT_PORTS:
        add_check(
            "listener", "pass", f"Dedicated loopback listener active on 127.0.0.1:{PORT}",
            {**details, "listening": True, "method": "netstat"},
        )
    else:
        add_check("listener", "fail", f"No LISTEN socket found on 127.0.0.1:{PORT} via netstat",
                  {**details, "reason": "no_matching_socket"})


def check_default_proxy_ports():
    if NETSTAT_STATUS != "ok":
        add_check("default_proxy_ports", "skip", "Default proxy listeners could not be enumerated",
                  {"reason": NETSTAT_STATUS})
        return

    # The required listener check owns the dedicated port. Report its use of a
    # default port here once, separately from other listeners at default ports.
    default_ports = NETSTAT_PORTS - {"dedicated"}
    other_ports = sorted(int(port) for port in default_ports - {PORT_STR})
    dedicated_is_default = PORT_STR in default_ports
    details = {"listeningPorts": other_ports, "dedicatedIsDefault": dedicated_is_default}
    observations = []
    if other_ports:
        observations.append("TCP listeners at common default proxy ports: " + ", ".join(map(str, other_ports)))
    if dedicated_is_default:
        observations.append(f"The configured dedicated port {PORT} is a common default with an active TCP listener")
    if observations:
        observations.append("Use separate high loopback ports for the general mixed proxy (e.g. 17890) and Claude (e.g. 17896)")
        add_check("default_proxy_ports", "warn", ". ".join(observations), details)
    else:
        add_check("default_proxy_ports", "pass", "No TCP listener at a common default proxy port", details)


def unported_loopback_token(raw_token):
    """Return canonical loopback host ONLY if token is unported (rejects localhost:1, [::1]:1)."""
    token = raw_token.strip().lower()
    if token in ("localhost", "127.0.0.1", "::1", "[::1]"):
        return "::1" if token in ("::1", "[::1]") else token
    return None


def strip_optional_port_for_bypass_check(raw_token):
    token = raw_token.strip().lower()
    if token.startswith("[") and "]" in token:
        return token[1:token.index("]")]
    if token.count(":") == 1:
        host, maybe_port = token.rsplit(":", 1)
        if maybe_port.isdigit():
            return host
    return token


def is_protected_or_wildcard_bypass(raw_token):
    token = strip_optional_port_for_bypass_check(raw_token)
    if token in CATCH_ALL_BYPASS_TOKENS:
        return True
    cleaned = token.lstrip("*").lstrip(".")
    if not cleaned:
        return True
    for domain in PROTECTED_DOMAINS:
        if cleaned == domain or cleaned.endswith("." + domain):
            return True
    return False


def check_settings():
    if not os.path.exists(SETTINGS_PATH):
        add_check("settings", "fail", "Claude settings file not found", {"exists": False})
        return

    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        add_check(
            "settings",
            "fail",
            f"Unable to parse Claude settings JSON ({type(exc).__name__})",
            {"exists": True, "validJson": False},
        )
        return

    if not isinstance(data, dict) or not isinstance(data.get("env"), dict):
        add_check(
            "settings",
            "fail",
            "Claude settings JSON missing 'env' object",
            {"exists": True, "validJson": True, "hasEnv": False},
        )
        return

    env = data["env"]
    # Strictly allowlist ONLY the 6 proxy keys and NEVER emit raw values, URLs, credentials, or hostnames.
    sanitized_keys = {}
    problems = []

    for key in PROXY_KEYS:
        val = env.get(key)
        present = isinstance(val, str) and len(val) > 0
        matches = val == EXPECTED_PROXY
        has_creds = isinstance(val, str) and ("@" in val)
        sanitized_keys[key] = {
            "present": present,
            "matchesExpected": matches,
            "hasCredentials": has_creds,
        }
        if not matches:
            problems.append(f"{key} mismatch")

    for key in NO_PROXY_KEYS:
        val = env.get(key)
        if not isinstance(val, str) or not val.strip():
            sanitized_keys[key] = {
                "present": False,
                "hasLoopback": False,
                "hasWildcardOrProtectedBypass": False,
                "entryCount": 0,
            }
            problems.append(f"{key} missing")
            continue

        raw_tokens = [t for t in re.split(r"[,\s]+", val.strip()) if t]
        loopback_set = {lb for lb in (unported_loopback_token(t) for t in raw_tokens) if lb is not None}
        has_loopback = {"localhost", "127.0.0.1", "::1"}.issubset(loopback_set)
        has_bypass = any(is_protected_or_wildcard_bypass(t) for t in raw_tokens)
        sanitized_keys[key] = {
            "present": True,
            "hasLoopback": has_loopback,
            "hasWildcardOrProtectedBypass": has_bypass,
            "entryCount": len(raw_tokens),
        }
        if not has_loopback:
            problems.append(f"{key} missing unported IPv4/IPv6 loopback entries")
        if has_bypass:
            problems.append(f"{key} contains wildcard or protected-domain bypass")

    if not problems:
        add_check(
            "settings",
            "pass",
            f"All 4 proxy keys pinned to loopback port {PORT} with safe IPv4/IPv6 loopback NO_PROXY",
            {"proxyKeys": sanitized_keys},
        )
    else:
        add_check(
            "settings",
            "fail",
            "Proxy pinning incomplete: " + "; ".join(problems),
            {"proxyKeys": sanitized_keys},
        )


def load_plist_only(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    return plistlib.loads(raw)


def read_privacy_file(path, *, dir_fd=None):
    """Open only bounded regular files. Optional checks never print I/O errors or payloads."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise ValueError("not a regular file")
        data = fh.read(MAX_PRIVACY_FILE_BYTES + 1)
        if len(data) > MAX_PRIVACY_FILE_BYTES:
            raise ValueError("file exceeds privacy audit limit")
        return data


def load_privacy_json(raw):
    # Last-key-wins decoding can silently discard a module or a breadcrumb list.
    def unique_object(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate JSON key")
        return obj

    def reject_constant(_value):
        raise ValueError("invalid JSON constant")

    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant)


def is_asar_file_or_link(entry):
    link = entry.get("link")
    size = entry.get("size")
    offset = entry.get("offset")
    if "size" in entry and (type(size) is not int or size < 0):
        return False
    return ((isinstance(link, str) and bool(link))
            or entry.get("unpacked") is True
            or (size is not None and isinstance(offset, str)
                and re.fullmatch(r"[0-9]+", offset) is not None))


def is_umber_finch_entry(entries):
    entry = entries.get("umber-finch.bin") if isinstance(entries, dict) else None
    return isinstance(entry, dict) and "files" not in entry and is_asar_file_or_link(entry)


def find_asar_umber_finch(path):
    """Return a fixed, bundle-relative location hint from the ASAR index."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    # Unbuffered reads keep the kernel read boundary at the end of the TOC.
    with os.fdopen(fd, "rb", buffering=0) as fh:
        file_stat = os.fstat(fh.fileno())
        if not stat.S_ISREG(file_stat.st_mode):
            raise ValueError("not a regular ASAR file")
        raw16 = fh.read(16)
        if len(raw16) != 16:
            raise ValueError("truncated ASAR header")
        header_data_size, pickle_size, payload_size, str_len = struct.unpack("<IIII", raw16)
        aligned_str_len = (str_len + 3) & ~3
        if (header_data_size != 4 or not 0 < str_len <= MAX_ASAR_TOC_BYTES
                or payload_size < 4 + aligned_str_len or pickle_size != 4 + payload_size
                or 16 + str_len > file_stat.st_size or 8 + pickle_size > file_stat.st_size):
            raise ValueError("invalid ASAR header sizes")

        toc = bytearray(str_len)
        remaining = memoryview(toc)
        while remaining:
            read = fh.readinto(remaining)
            if not read:
                raise ValueError("truncated ASAR TOC")
            remaining = remaining[read:]

    tree = load_privacy_json(toc.decode("utf-8"))
    files = tree.get("files") if isinstance(tree, dict) else None
    if not isinstance(files, dict):
        raise ValueError("invalid ASAR root")
    resources = files.get("resources")
    if isinstance(resources, dict) and is_umber_finch_entry(resources.get("files")):
        return "Contents/Resources/app.asar!/resources/umber-finch.bin"

    pending = [files]
    malformed = False
    while pending:
        entries = pending.pop()
        if is_umber_finch_entry(entries):
            return "Contents/Resources/app.asar (umber-finch.bin outside resources/)"
        if "umber-finch.bin" in entries:
            malformed = True
        for entry in entries.values():
            if not isinstance(entry, dict):
                malformed = True
            elif "files" in entry:
                children = entry["files"]
                if isinstance(children, dict):
                    pending.append(children)
                else:
                    malformed = True
            elif not is_asar_file_or_link(entry):
                malformed = True
    if malformed:
        raise ValueError("invalid ASAR directory structure")
    return None


def bundle_entry_exists(path):
    """Confirm a directory entry without following its final symlink."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    return True


def check_desktop_bundle():
    bundle = os.path.join(APPS_DIR, "Claude.app")
    contents = os.path.join(bundle, "Contents")
    if not (sys.platform == "darwin" or os.environ.get("AUDIT_APPS_DIR")):
        add_check("claude_desktop_bundle", "skip", "Claude Desktop bundle check is macOS-only",
                  {"reason": "unsupported_platform"})
        return
    if not os.path.isdir(bundle):
        add_check("claude_desktop_bundle", "skip", "Claude.app was not found", {"reason": "app_not_found"})
        return

    plist_issue = None
    plist = None
    try:
        raw = read_privacy_file(os.path.join(contents, "Info.plist"))
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        plist_issue = "unreadable_plist"
    else:
        try:
            plist = plistlib.loads(raw)
        except Exception:
            # plistlib can also raise implementation-specific exceptions for
            # well-formed XML with invalid values. Never print parser details.
            plist_issue = "invalid_plist"

    version = None
    if isinstance(plist, dict):
        for key in ("CFBundleShortVersionString", "CFBundleVersion"):
            value = plist.get(key)
            if isinstance(value, str) and DESKTOP_VERSION_RE.fullmatch(value):
                version = value
                break

    disk_locations = (
        "Contents/Resources/umber-finch.bin",
        "Contents/Resources/app.asar.unpacked/resources/umber-finch.bin",
    )
    module_location = None
    disk_unverified = False
    for path in disk_locations:
        try:
            if stat.S_ISREG(os.lstat(os.path.join(bundle, path)).st_mode):
                module_location = path
                break
            disk_unverified = True
        except FileNotFoundError:
            continue
        except NotADirectoryError:
            # An extracted path cannot contain the module in this case.
            # The direct ASAR probe below checks for a broken Resources path.
            continue
        except OSError:
            disk_unverified = True

    asar_unverified = False
    asar_path = os.path.join(contents, "Resources", "app.asar")
    if module_location is None:
        try:
            if bundle_entry_exists(asar_path):
                module_location = find_asar_umber_finch(asar_path)
        except (OSError, ValueError, RecursionError):
            asar_unverified = True

    details = {"version": version, "umberFinchPresent": module_location is not None}
    issue_summary = {
        "invalid_plist": "Claude.app Info.plist could not be parsed.",
        "unreadable_plist": "Claude.app Info.plist could not be read.",
    }.get(plist_issue)
    if plist_issue:
        details["versionIssue"] = plist_issue
    if module_location is not None:
        details["umberFinchLocation"] = module_location
        add_check(
            "claude_desktop_bundle", "warn",
            f"Claude.app {version or '(version unavailable)'} includes umber-finch.bin at {module_location}. "
            + (f"{issue_summary} " if issue_summary else "")
            + "The vendor disabled the test and removed the component in Windows 20.3155.2 and macOS universal 19.39161.8. "
            "Check for an official darwin/arm64 20.3155.2+ update or use Claude Code CLI for routine coding.",
            details,
        )
    elif asar_unverified or disk_unverified:
        details["asarIssue"] = "asar_unverified"
        summary = ("Claude.app Contents/Resources/app.asar directory index could not be verified."
                   if asar_unverified else "Claude.app extracted resource paths could not be verified.")
        add_check(
            "claude_desktop_bundle", "warn",
            summary + (f" {issue_summary}" if issue_summary else ""),
            details,
        )
    elif issue_summary:
        add_check("claude_desktop_bundle", "warn", issue_summary, details)
    elif version is None:
        add_check("claude_desktop_bundle", "skip", "Claude.app version unavailable", details)
    else:
        add_check("claude_desktop_bundle", "pass", f"Claude.app {version} has no umber-finch.bin", details)


@contextmanager
def sentry_folder(path, *, dir_fd=None):
    # Pin each folder before opening a child. O_NOFOLLOW on the file alone
    # would still allow a linked queue folder to redirect the read.
    # A trailing slash would resolve the link before the final component check.
    path = path.rstrip(os.sep) or os.sep
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
    try:
        yield fd
    finally:
        os.close(fd)


def read_sentry_count(folder, name, breadcrumbs=False):
    try:
        raw = read_privacy_file(name, dir_fd=folder).decode("utf-8-sig")
        if not breadcrumbs and not raw.strip():
            return "empty", 0
        data = load_privacy_json(raw)
    except FileNotFoundError:
        return "missing", None
    except (OSError, ValueError, RecursionError):
        return "unavailable", None

    if breadcrumbs:
        if not isinstance(data, dict):
            return "unavailable", None
        # Sentry storage can put breadcrumbs at the root or under scope.
        scope = data.get("scope")
        data = data.get("breadcrumbs", scope.get("breadcrumbs") if isinstance(scope, dict) else None)
    if isinstance(data, list):
        return ("present" if breadcrumbs or data else "empty"), len(data)
    return "unavailable", None


def check_sentry_cache():
    if not (sys.platform == "darwin" or os.environ.get("AUDIT_SENTRY_DIR")):
        add_check("claude_sentry_cache", "skip", "Claude Desktop Sentry check is macOS-only",
                  {"reason": "unsupported_platform"})
        return
    try:
        with sentry_folder(SENTRY_DIR) as cache:
            try:
                os.stat("dump-organizations.json", dir_fd=cache, follow_symlinks=False)
                org_present = True
            except FileNotFoundError:
                org_present = False
            scope_state, breadcrumbs = read_sentry_count(cache, "scope_v3.json", breadcrumbs=True)
            try:
                with sentry_folder("queue", dir_fd=cache) as queue:
                    queue_state, queue_entries = read_sentry_count(queue, "queue-v2.json")
            except FileNotFoundError:
                queue_state, queue_entries = "missing", None
            except OSError:
                queue_state, queue_entries = "unavailable", None
    except FileNotFoundError:
        add_check("claude_sentry_cache", "skip", "Claude Desktop Sentry directory was not found",
                  {"reason": "cache_not_found"})
        return
    except OSError:
        add_check("claude_sentry_cache", "skip", "Claude Desktop Sentry cache could not be inspected",
                  {"reason": "cache_unavailable"})
        return

    details = {
        "queueState": queue_state, "queueEntries": queue_entries,
        "scopePresent": scope_state != "missing", "breadcrumbs": breadcrumbs, "organizationsPresent": org_present,
    }
    if queue_state in ("present", "unavailable") or details["scopePresent"] or org_present:
        observations = []
        if queue_state != "missing":
            observations.append(f"queue entries: {queue_entries if queue_entries is not None else 'unavailable'}")
        if details["scopePresent"]:
            observations.append(f"scope breadcrumbs: {breadcrumbs if breadcrumbs is not None else 'unavailable'}")
        if org_present:
            observations.append("organization cache present")
        add_check(
            "claude_sentry_cache", "warn",
            "Sentry cache metadata (" + ", ".join(observations) + ").",
            details,
        )
    else:
        add_check("claude_sentry_cache", "pass", "No queued Sentry entries or persisted context found", details)


def optional_command_output(command, *args):
    if not command:
        return None
    try:
        result = subprocess.run([command, *args], capture_output=True, text=True, errors="replace",
                                timeout=6, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def check_duet_widget():
    if not (sys.platform == "darwin" or os.environ.get("AUDIT_PLUGINKIT_CMD") or os.environ.get("AUDIT_PS_CMD")):
        add_check("claude_duet_widget", "skip", "Claude Duet widget check is macOS-only",
                  {"reason": "unsupported_platform"})
        return

    # Report only the election state and the exact executable match. Registration
    # with the default election permits use but does not imply a widget was placed.
    plugins = optional_command_output(PLUGINKIT_CMD, "-m", "-i", WIDGET_ID)
    processes = optional_command_output(PS_CMD, "-axo", "comm=")
    elections = set()
    unknown = plugins is None
    for line in (plugins or "").splitlines():
        match = re.fullmatch(r"\s*([+!=?\-]?)\s*" + re.escape(WIDGET_ID) + r"(?:\([^)]*\))?\s*", line)
        if match:
            elections.add(match[1].strip())
        elif line.strip():
            unknown = True
    registered = True if elections else (None if unknown else False)
    enabled = bool(elections & {"", "+", "!"})
    if not enabled and (unknown or elections & {"?", "="}):
        enabled = None
    running = None
    if processes and processes.strip():
        running = any(os.path.basename(line.strip()) == WIDGET_EXECUTABLE for line in processes.splitlines())
        if not running and "\ufffd" in processes:
            running = None
    details = {"enabled": enabled, "running": running, "registered": registered}
    if enabled or running:
        add_check(
            "claude_duet_widget", "warn",
            f"Claude Duet widget is permitted or running. If unused, run pluginkit -e ignore -i {WIDGET_ID}. "
            f"Restore the default election with pluginkit -e default -i {WIDGET_ID}. "
            "The use election explicitly enables the widget. These elections preserve the app signature "
            "(check with codesign --verify --strict).",
            details,
        )
    elif enabled is None or running is None:
        add_check("claude_duet_widget", "skip", "Claude Duet widget state could not be fully verified", details)
    elif not claude_duet_installed and not elections:
        add_check("claude_duet_widget", "skip", "Claude Duet widget was not found", details)
    else:
        add_check("claude_duet_widget", "pass", "Claude Duet widget is inactive", details)


def strict_bool(val):
    return val if isinstance(val, bool) else None


def objc_bool_truthy(val):
    """Match Objective-C NSNumber/NSString boolValue semantics (any non-zero int or True is truthy)."""
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val != 0
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "yes", "y")
    return False


def strict_int(val):
    return val if isinstance(val, int) and not isinstance(val, bool) else None


def normalize_hosts_token(token):
    normalized = token.strip().lower()
    if normalized.endswith("."):
        normalized = normalized[:-1]
    return normalized


def hosts_domain_matches(hostname, domain):
    return hostname == domain or hostname.endswith("." + domain)


def classify_hosts_entry(hostname):
    for domain in CORE_HOSTS_DOMAINS:
        if hosts_domain_matches(hostname, domain):
            return "core"
    for domain in RELATED_HOSTS_DOMAINS:
        if hosts_domain_matches(hostname, domain):
            return "related"
    return None


def is_valid_hosts_address(token):
    """Accept IPv4 or IPv6, allowing a non-empty %scope suffix only on IPv6."""
    if "%" in token:
        if token.count("%") != 1:
            return False
        address, scope = token.split("%", 1)
        if not scope:
            return False
        try:
            return isinstance(ipaddress.ip_address(address), ipaddress.IPv6Address)
        except ValueError:
            return False
    try:
        ipaddress.ip_address(token)
        return True
    except ValueError:
        return False


def parse_hosts_entries(content):
    entries = []
    for line_number, raw_line in enumerate(content.splitlines(), 1):
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        if not is_valid_hosts_address(parts[0]):
            continue
        for alias in parts[1:]:
            hostname = normalize_hosts_token(alias)
            if hostname:
                entries.append((line_number, hostname))
    return entries


def check_hosts_file():
    """Read-only /etc/hosts audit: core domain rewrites fail, related rewrites warn, unreadable is unverified."""
    if not HOSTS_FILE:
        add_check(
            "hosts_file",
            "unverified",
            "Hosts file path is empty; unable to check for Claude domain rewrites",
            {"exists": False, "readable": False, "reason": "empty_path"},
        )
        return

    try:
        fd = os.open(HOSTS_FILE, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        add_check(
            "hosts_file",
            "unverified",
            "Hosts file not found; unable to check for Claude domain rewrites",
            {"exists": False, "readable": False, "reason": "missing"},
        )
        return
    except OSError as exc:
        add_check(
            "hosts_file",
            "unverified",
            f"Hosts file unreadable ({type(exc).__name__}); unable to check for Claude domain rewrites",
            {"exists": True, "readable": False, "reason": "unreadable"},
        )
        return
    try:
        file_stat = os.fstat(fd)
        if not stat.S_ISREG(file_stat.st_mode):
            add_check(
                "hosts_file",
                "unverified",
                "Hosts file is not a regular file; unable to check for Claude domain rewrites",
                {"exists": True, "readable": False, "reason": "not_regular_file"},
            )
            return
        if file_stat.st_size > MAX_HOSTS_BYTES:
            add_check(
                "hosts_file",
                "unverified",
                "Hosts file exceeds 16 MiB limit; unable to check for Claude domain rewrites",
                {"exists": True, "readable": False, "reason": "too_large", "sizeLimitBytes": MAX_HOSTS_BYTES},
            )
            return
        with os.fdopen(fd, "rb") as fh:
            fd = -1
            raw_content = fh.read(MAX_HOSTS_BYTES + 1)
    except OSError as exc:
        add_check(
            "hosts_file",
            "unverified",
            f"Hosts file unreadable ({type(exc).__name__}); unable to check for Claude domain rewrites",
            {"exists": True, "readable": False, "reason": "unreadable"},
        )
        return
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass

    if len(raw_content) > MAX_HOSTS_BYTES:
        add_check(
            "hosts_file",
            "unverified",
            "Hosts file exceeds 16 MiB limit; unable to check for Claude domain rewrites",
            {"exists": True, "readable": False, "reason": "too_large", "sizeLimitBytes": MAX_HOSTS_BYTES},
        )
        return
    content = raw_content.decode("utf-8-sig", "replace")

    entries = parse_hosts_entries(content)
    core_matches = set()
    related_matches = set()
    for _, hostname in entries:
        category = classify_hosts_entry(hostname)
        if category == "core":
            core_matches.add(hostname)
        elif category == "related":
            related_matches.add(hostname)

    core_list = sorted(core_matches)
    related_list = sorted(related_matches)
    details = {
        "exists": True,
        "readable": True,
        "entryCount": len(entries),
        "coreMatches": core_list[:20],
        "relatedMatches": related_list[:20],
        "coreMatchCount": len(core_list),
        "relatedMatchCount": len(related_list),
    }

    if core_list:
        preview = ", ".join(core_list[:5])
        suffix = f" (+{len(core_list) - 5} more)" if len(core_list) > 5 else ""
        add_check(
            "hosts_file",
            "fail",
            f"Hosts file rewrites core Claude domain(s): {preview}{suffix}; this can change connection targets",
            details,
        )
    elif related_list:
        preview = ", ".join(related_list[:5])
        suffix = f" (+{len(related_list) - 5} more)" if len(related_list) > 5 else ""
        add_check(
            "hosts_file",
            "warn",
            f"Hosts file rewrites related Claude/telemetry domain(s): {preview}{suffix}; verify this is intentional",
            details,
        )
    else:
        add_check(
            "hosts_file",
            "pass",
            f"Hosts file has no Claude-related domain rewrites ({len(entries)} hostname entry/entries scanned)",
            details,
        )


def check_lulu_preferences():
    global resolved_active_rules_path, lulu_disabled_for_flclash

    if flclash_uses_tun():
        lulu_app = os.path.exists(os.path.join(APPS_DIR, "LuLu.app"))
        if not lulu_app and not os.path.exists(LULU_PLIST_PATH):
            add_check(
                "lulu_preferences",
                "skip",
                "LuLu is optional with FlClash and not installed",
                {"client": "flclash", "optional": True, "exists": False},
            )
            return
        if not os.path.exists(LULU_PLIST_PATH):
            add_check(
                "lulu_preferences",
                "unverified",
                "LuLu.app is present with FlClash but preferences plist was not found; verify it does not block Claude Desktop under TUN",
                {"client": "flclash", "optional": True, "exists": False},
            )
            return
        try:
            prefs = load_plist_only(LULU_PLIST_PATH)
        except PermissionError:
            add_check(
                "lulu_preferences",
                "unverified",
                "LuLu preferences plist requires elevated privileges to read; verify LuLu does not block Claude Desktop under FlClash TUN",
                {"client": "flclash", "optional": True, "exists": True, "readable": False},
            )
            return
        except Exception as exc:
            add_check(
                "lulu_preferences",
                "unverified",
                f"Failed to parse LuLu preferences plist ({type(exc).__name__}); verify LuLu does not block Claude Desktop under FlClash TUN",
                {"client": "flclash", "optional": True, "exists": True, "readable": True},
            )
            return
        if isinstance(prefs, dict):
            raw_profile = prefs.get("currentProfile")
            if isinstance(raw_profile, str) and raw_profile.strip() and not LULU_RULES_EXPLICIT:
                base_dir = os.path.dirname(os.path.abspath(LULU_PLIST_PATH))
                resolved_active_rules_path = os.path.join(base_dir, raw_profile.strip(), "rules.plist")
            if objc_bool_truthy(prefs.get("disabled")) is True:
                lulu_disabled_for_flclash = True
                add_check(
                    "lulu_preferences",
                    "pass",
                    "LuLu is installed with FlClash but disabled",
                    {"client": "flclash", "optional": True, "disabled": True},
                )
                return
        add_check(
            "lulu_preferences",
            "pass",
            "LuLu is installed with FlClash (optional); checking rules for Claude Desktop TUN compatibility",
            {"client": "flclash", "optional": True, "disabled": False},
        )
        return

    if not os.path.exists(LULU_PLIST_PATH):
        add_check(
            "lulu_preferences",
            "unverified",
            "LuLu preferences plist not found; verify LuLu passive mode manually in LuLu UI",
            {"exists": False, "hasActiveProfile": False, "activeProfileState": "none"},
        )
        return

    try:
        prefs = load_plist_only(LULU_PLIST_PATH)
    except PermissionError:
        add_check(
            "lulu_preferences",
            "unverified",
            "LuLu preferences plist requires elevated privileges to read; verify in LuLu UI",
            {"exists": True, "readable": False, "hasActiveProfile": False, "activeProfileState": "none"},
        )
        return
    except Exception as exc:
        add_check(
            "lulu_preferences",
            "fail",
            f"Failed to parse LuLu preferences plist ({type(exc).__name__})",
            {"exists": True, "readable": True, "hasActiveProfile": False, "activeProfileState": "none"},
        )
        return

    if not isinstance(prefs, dict):
        add_check(
            "lulu_preferences",
            "fail",
            "LuLu preferences plist root is not a dictionary",
            {"hasActiveProfile": False, "activeProfileState": "none"},
        )
        return

    raw_profile = prefs.get("currentProfile")
    has_active_profile = isinstance(raw_profile, str) and bool(raw_profile.strip())
    active_profile_state = "none"
    target = prefs

    if has_active_profile:
        base_dir = os.path.dirname(os.path.abspath(LULU_PLIST_PATH))
        profile_dir = os.path.join(base_dir, raw_profile.strip())
        if not LULU_RULES_EXPLICIT:
            resolved_active_rules_path = os.path.join(profile_dir, "rules.plist")
        profile_prefs_path = os.path.join(profile_dir, "preferences.plist")
        if not os.path.exists(profile_prefs_path):
            # Never silently reuse root preferences as verified when active profile prefs are missing.
            add_check(
                "lulu_preferences",
                "unverified",
                "Active LuLu profile preferences.plist not found; verify active profile settings in LuLu UI",
                {"hasActiveProfile": True, "activeProfileState": "missing"},
            )
            return
        try:
            prof_prefs = load_plist_only(profile_prefs_path)
        except PermissionError:
            add_check(
                "lulu_preferences",
                "unverified",
                "Active LuLu profile preferences require elevated privileges to read; verify in LuLu UI",
                {"hasActiveProfile": True, "activeProfileState": "unreadable"},
            )
            return
        except Exception as exc:
            add_check(
                "lulu_preferences",
                "fail",
                f"Failed to parse active LuLu profile preferences plist ({type(exc).__name__})",
                {"hasActiveProfile": True, "activeProfileState": "parse_error"},
            )
            return
        if not isinstance(prof_prefs, dict):
            add_check(
                "lulu_preferences",
                "fail",
                "Active LuLu profile preferences plist root is not a dictionary",
                {"hasActiveProfile": True, "activeProfileState": "parse_error"},
            )
            return
        active_profile_state = "loaded"
        # LuLu Preferences.m loads active profile preferences directly without inheriting root keys.
        target = prof_prefs

    disabled_raw = target.get("disabled")
    passive_mode_raw = target.get("passiveMode")
    passive_action_raw = target.get("passiveModeAction")
    passive_rules_raw = target.get("passiveModeRules")
    allow_localhost_explicit = "allowLocalHost" in target
    allow_localhost_raw = target.get("allowLocalHost")
    use_allow_list_raw = target.get("useAllowList")

    disabled = objc_bool_truthy(disabled_raw)
    passive_mode = strict_bool(passive_mode_raw)
    passive_action = strict_int(passive_action_raw)
    passive_rules = strict_int(passive_rules_raw)
    allow_localhost = strict_bool(allow_localhost_raw) if allow_localhost_explicit else True
    use_allow_list = objc_bool_truthy(use_allow_list_raw) if use_allow_list_raw is not None else False

    # Strictly typed sanitized details only (never emit raw currentProfile string or paths).
    details = {
        "hasActiveProfile": has_active_profile,
        "activeProfileState": active_profile_state,
        "disabled": disabled,
        "passiveMode": passive_mode,
        "passiveModeAction": passive_action,
        "passiveModeRules": passive_rules,
        "allowLocalHost": allow_localhost,
        "allowLocalHostExplicit": allow_localhost_explicit,
        "useAllowList": use_allow_list,
    }

    issues = []
    if disabled is True:
        issues.append("LuLu firewall is disabled")
    if passive_mode is not True:
        issues.append("passiveMode must be true")
    if passive_action != 0:
        issues.append("passiveModeAction must be 0")
    if passive_rules != 0:
        issues.append("passiveModeRules must be 0")
    if allow_localhost_raw is not False:
        issues.append("allowLocalHost must be explicitly false (LuLu defaults unset to true)")
    if use_allow_list is True:
        issues.append("global_allowlist_enabled (useAllowList=true evaluates before per-process rules)")

    if not issues:
        add_check(
            "lulu_preferences",
            "pass",
            "LuLu active passive mode verified (disabled=false, passiveMode=true, action=0, rules=0, allowLocalHost=false, useAllowList=false)",
            details,
        )
    else:
        add_check(
            "lulu_preferences",
            "fail",
            "LuLu passive mode misconfigured: " + "; ".join(issues),
            details,
        )


def decode_ns_keyed_archive(archive):
    objects = archive.get("$objects")
    top = archive.get("$top")
    if not isinstance(objects, list) or not isinstance(top, dict):
        raise ValueError("Invalid NSKeyedArchiver structure")

    memo = {}

    def resolve(node, stack):
        uid_idx = None
        if isinstance(node, plistlib.UID):
            uid_idx = node.data
        elif isinstance(node, dict) and len(node) == 1 and isinstance(node.get("CF$UID"), int):
            uid_idx = node["CF$UID"]
        if uid_idx is not None:
            if uid_idx in memo:
                return memo[uid_idx]
            if uid_idx in stack or uid_idx < 0 or uid_idx >= len(objects):
                return None
            stack.add(uid_idx)
            val = resolve(objects[uid_idx], stack)
            stack.remove(uid_idx)
            memo[uid_idx] = val
            return val
        if node == "$null":
            return None
        if isinstance(node, list):
            return [resolve(item, stack) for item in node]
        if isinstance(node, dict):
            if "NS.keys" in node and "NS.objects" in node:
                keys = resolve(node["NS.keys"], stack) or []
                vals = resolve(node["NS.objects"], stack) or []
                out = {}
                for k, v in zip(keys, vals):
                    if isinstance(k, str):
                        out[k] = v
                return out
            if "NS.objects" in node and len(node) <= 3:
                return resolve(node["NS.objects"], stack)
            if "NS.string" in node and len(node) <= 2:
                return node["NS.string"]
            out = {}
            for k, v in node.items():
                if k == "$class":
                    cls_obj = resolve(v, stack)
                    if isinstance(cls_obj, dict) and isinstance(cls_obj.get("$classname"), str):
                        out["__class__"] = cls_obj["$classname"]
                    continue
                out[k] = resolve(v, stack)
            return out
        return node

    root_uid = top.get("root")
    if root_uid is None and top:
        root_uid = next(iter(top.values()))
    return resolve(root_uid, set())


def normalize_action(raw_action):
    if raw_action in (1, "1", "allow", "ALLOW", True):
        return "allow"
    if raw_action in (0, "0", "block", "BLOCK", False):
        return "block"
    return None


def collect_authority_strings(node, cs_info):
    auths = []
    for candidate in (
        node.get("signatureAuthorities"),
        cs_info.get("signatureAuthorities"),
        cs_info.get("authorities"),
    ):
        if isinstance(candidate, str):
            auths.append(candidate)
        elif isinstance(candidate, list):
            auths.extend(s for s in candidate if isinstance(s, str))
    return auths


def extract_rules_from_decoded_archive(decoded):
    """Extract normalized active LuLu Rule dicts strictly from top-level {outerBucket: {rules: [...]}} buckets."""
    extracted = []
    if not isinstance(decoded, dict):
        return extracted

    for outer_bucket, bucket_val in decoded.items():
        if outer_bucket == "__class__" or not isinstance(outer_bucket, str):
            continue

        if isinstance(bucket_val, dict) and isinstance(bucket_val.get("rules"), list):
            bucket_items = bucket_val["rules"]
        elif isinstance(bucket_val, list):
            bucket_items = bucket_val
        else:
            continue

        for node in bucket_items:
            if not isinstance(node, dict) or "action" not in node:
                continue
            if objc_bool_truthy(node.get("disabled")) or objc_bool_truthy(node.get("isDisabled")):
                continue
            action = normalize_action(node.get("action"))
            if action is None:
                continue

            cs_info = node.get("csInfo") if isinstance(node.get("csInfo"), dict) else {}
            rule_key = node.get("key") if isinstance(node.get("key"), str) else ""
            path_val = node.get("path") if isinstance(node.get("path"), str) else ""
            sig_id = (
                node.get("signatureIdentifier")
                or cs_info.get("signatureIdentifier")
                or cs_info.get("signingID")
                or cs_info.get("identifier")
                or ""
            )
            if not isinstance(sig_id, str):
                sig_id = ""
            authorities = collect_authority_strings(node, cs_info)
            addr = str(node.get("endpointAddr") or "*").strip() or "*"
            port = str(node.get("endpointPort") or "*").strip() or "*"
            scope = str(node.get("scope") or "").strip().lower()

            is_global = (
                outer_bucket in GLOBAL_RULE_KEYS
                or rule_key == "*"
                or path_val == "*"
                or objc_bool_truthy(node.get("isGlobal"))
                or scope == "global"
            )
            is_dir = outer_bucket.endswith("/*") or path_val.endswith("/*")

            extracted.append({
                "outerBucket": outer_bucket,
                "key": rule_key,
                "path": path_val,
                "signatureIdentifier": sig_id,
                "authorities": authorities,
                "endpointAddr": addr,
                "endpointPort": port,
                "action": action,
                "isDirectory": is_dir,
                "isGlobal": is_global,
            })

    return extracted


def rule_matches_anthropic_identity(rule, ident):
    """Credit a signing identity ONLY when the Rule resides in the matching native outer bucket <signingId>:<authority>."""
    if rule["isGlobal"] or rule["isDirectory"]:
        return False

    outer = rule["outerBucket"]
    if not outer or ":" not in outer:
        return False
    prefix, authority = outer.split(":", 1)
    if prefix != ident:
        return False

    has_team_in_auths = any(ANTHROPIC_TEAM_ID in a for a in rule["authorities"])
    return (ANTHROPIC_TEAM_ID in authority) or has_team_in_auths


def directory_prefix_overlaps_protected_claude(dir_pattern, claude_code_prefixes):
    """Return True if a wildcard directory rule (ending with /*) is a parent or subdirectory of protected Claude paths."""
    if not dir_pattern.endswith("/*"):
        return False
    prefix = dir_pattern[:-1]  # keep trailing slash, e.g. /Applications/Claude.app/ or /
    if not prefix.endswith("/"):
        return False

    for app_prefix in (CLAUDE_APP_DIR_PREFIX, CLAUDE_DUET_DIR_PREFIX):
        app_target = app_prefix + "/"
        if app_target.startswith(prefix) or prefix.startswith(app_target):
            return True

    if CLAUDE_CODE_DIR_SUFFIX + "/" in prefix:
        return True
    for cc_prefix in claude_code_prefixes:
        if cc_prefix.startswith(prefix) or prefix.startswith(cc_prefix):
            return True
    return False


def check_lulu_rules():
    rules_path = resolved_active_rules_path
    if flclash_uses_tun():
        if lulu_disabled_for_flclash:
            add_check(
                "lulu_rules",
                "skip",
                "LuLu is disabled, so its rules will not block Claude Desktop under FlClash TUN",
                {"client": "flclash", "optional": True, "disabled": True},
            )
            return
        lulu_app = os.path.exists(os.path.join(APPS_DIR, "LuLu.app"))
        if not lulu_app and not os.path.exists(LULU_PLIST_PATH) and not (LULU_RULES_EXPLICIT and os.path.exists(rules_path)):
            add_check(
                "lulu_rules",
                "skip",
                "LuLu is optional with FlClash and not installed",
                {"client": "flclash", "optional": True, "exists": False},
            )
            return
        if not os.path.exists(rules_path):
            add_check(
                "lulu_rules",
                "unverified",
                "LuLu is present with FlClash but rules plist was not found; verify Claude Desktop is not blocked under TUN",
                {"client": "flclash", "optional": True, "exists": False},
            )
            return
        try:
            raw_data = load_plist_only(rules_path)
        except PermissionError:
            add_check(
                "lulu_rules",
                "unverified",
                "LuLu rules plist requires elevated privileges to read; verify Claude Desktop is not blocked under FlClash TUN",
                {"client": "flclash", "optional": True, "exists": True, "readable": False},
            )
            return
        except Exception as exc:
            add_check(
                "lulu_rules",
                "unverified",
                f"Could not parse LuLu rules plist ({type(exc).__name__}); verify Claude Desktop is not blocked under FlClash TUN",
                {"client": "flclash", "optional": True, "exists": True, "readable": True},
            )
            return
        if not (isinstance(raw_data, dict) and raw_data.get("$archiver") == "NSKeyedArchiver"):
            add_check(
                "lulu_rules",
                "unverified",
                "Unrecognized LuLu rules format; verify Claude Desktop is not blocked under FlClash TUN",
                {"client": "flclash", "optional": True},
            )
            return
        try:
            decoded = decode_ns_keyed_archive(raw_data)
            rules = extract_rules_from_decoded_archive(decoded)
        except Exception as exc:
            add_check(
                "lulu_rules",
                "unverified",
                f"Failed to decode NSKeyedArchiver LuLu rules ({type(exc).__name__}); verify Claude Desktop is not blocked under FlClash TUN",
                {"client": "flclash", "optional": True},
            )
            return
        if not isinstance(decoded, dict):
            add_check(
                "lulu_rules",
                "unverified",
                "Unrecognized LuLu archive root shape; verify Claude Desktop is not blocked under FlClash TUN",
                {"client": "flclash", "optional": True},
            )
            return
        unrecognized_buckets = sum(
            1
            for k, v in decoded.items()
            if k != "__class__"
            and isinstance(k, str)
            and not ((isinstance(v, dict) and isinstance(v.get("rules"), list)) or isinstance(v, list))
        )
        if unrecognized_buckets > 0:
            add_check(
                "lulu_rules",
                "unverified",
                f"LuLu archive has {unrecognized_buckets} unrecognized bucket(s); verify Claude Desktop is not blocked under FlClash TUN",
                {"client": "flclash", "optional": True, "unrecognizedBuckets": unrecognized_buckets},
            )
            return

        unrecognized_entries = 0
        for outer_bucket, bucket_val in decoded.items():
            if outer_bucket == "__class__" or not isinstance(outer_bucket, str):
                continue
            if isinstance(bucket_val, dict) and isinstance(bucket_val.get("rules"), list):
                bucket_items = bucket_val["rules"]
            elif isinstance(bucket_val, list):
                bucket_items = bucket_val
            else:
                continue
            for node in bucket_items:
                if not isinstance(node, dict) or "action" not in node:
                    unrecognized_entries += 1
                    continue
                if objc_bool_truthy(node.get("disabled")) or objc_bool_truthy(node.get("isDisabled")):
                    continue
                if normalize_action(node.get("action")) is None:
                    unrecognized_entries += 1
        if unrecognized_entries > 0:
            add_check(
                "lulu_rules",
                "unverified",
                f"LuLu archive contains {unrecognized_entries} unrecognized rule entr(ies); verify Claude Desktop is not blocked under FlClash TUN",
                {"client": "flclash", "optional": True, "unrecognizedEntries": unrecognized_entries},
            )
            return

        local_allow_eps = {("127.0.0.1", PORT_STR), ("127.0.0.1", PAC_PORT_STR)}

        def classify_entries(entries):
            blocks = [e for e in entries if e["action"] == "block"]
            if not blocks:
                return "clear"
            has_star_block = any(e["endpointAddr"] == "*" and e["endpointPort"] == "*" for e in blocks)
            has_v4_all = any(e["endpointAddr"] == "0.0.0.0/0" and e["endpointPort"] == "*" for e in blocks)
            has_v6_all = any(e["endpointAddr"] == "::/0" and e["endpointPort"] == "*" for e in blocks)
            has_non_local_allow = any(
                e["action"] == "allow" and (e["endpointAddr"], e["endpointPort"]) not in local_allow_eps
                for e in entries
            )
            if (has_star_block or (has_v4_all and has_v6_all)) and not has_non_local_allow:
                return "blocking"
            if any((e["endpointAddr"], e["endpointPort"]) not in local_allow_eps for e in blocks):
                return "ambiguous"
            return "clear"

        desktop_ids = list(DESKTOP_PAC_IDENTITIES) + ([CLAUDE_DUET_IDENTITY] if claude_duet_installed else [])
        blocking = []
        ambiguous = []
        matched_rule_ids = set()
        for ident in desktop_ids:
            entries = [r for r in rules if rule_matches_anthropic_identity(r, ident)]
            for r in entries:
                matched_rule_ids.add(id(r))
            verdict = classify_entries(entries)
            if verdict == "blocking":
                blocking.append(ident)
            elif verdict == "ambiguous":
                ambiguous.append(ident)
        app_dir_wildcard = CLAUDE_APP_DIR_PREFIX + "/*"
        dir_entries = [r for r in rules if r["outerBucket"] == app_dir_wildcard]
        for r in dir_entries:
            matched_rule_ids.add(id(r))
        dir_verdict = classify_entries(dir_entries)
        if dir_verdict == "blocking":
            blocking.append(app_dir_wildcard)
        elif dir_verdict == "ambiguous":
            ambiguous.append(app_dir_wildcard)

        # Cross-bucket check: global or overlapping directory rules may override or block Desktop under LuLu.
        other_allows = []
        other_blocks = []
        for r in rules:
            if id(r) in matched_rule_ids:
                continue
            applies_to_desktop = r["isGlobal"] or (
                r["isDirectory"] and (
                    r["outerBucket"].endswith("/*") and (
                        (CLAUDE_APP_DIR_PREFIX + "/").startswith(r["outerBucket"][:-1])
                        or r["outerBucket"][:-1].startswith(CLAUDE_APP_DIR_PREFIX + "/")
                        or (
                            claude_duet_installed
                            and (
                                (CLAUDE_DUET_DIR_PREFIX + "/").startswith(r["outerBucket"][:-1])
                                or r["outerBucket"][:-1].startswith(CLAUDE_DUET_DIR_PREFIX + "/")
                            )
                        )
                    )
                )
            )
            if not applies_to_desktop:
                continue
            ep = (r["endpointAddr"], r["endpointPort"])
            if r["action"] == "allow" and ep not in local_allow_eps:
                other_allows.append(r["outerBucket"])
            elif r["action"] == "block" and ep not in local_allow_eps:
                other_blocks.append(r["outerBucket"])

        if blocking and not other_allows:
            add_check(
                "lulu_rules",
                "fail",
                "LuLu rules block all outbound traffic for Claude Desktop (" + ", ".join(blocking) + "), which blocks Desktop under FlClash TUN",
                {"client": "flclash", "optional": True, "blockingIdentities": blocking},
            )
        elif blocking and other_allows:
            add_check(
                "lulu_rules",
                "unverified",
                "LuLu Desktop block rules coexist with other applicable Allow rules (" + ", ".join(sorted(set(other_allows))) + "); verify precedence manually under FlClash TUN",
                {"client": "flclash", "optional": True, "blockingIdentities": blocking, "otherAllowBuckets": sorted(set(other_allows))},
            )
        elif ambiguous or other_blocks:
            details = {"client": "flclash", "optional": True}
            if ambiguous:
                details["ambiguousIdentities"] = ambiguous
            if other_blocks:
                details["otherBlockBuckets"] = sorted(set(other_blocks))
            add_check(
                "lulu_rules",
                "unverified",
                "LuLu rules have partial, port-specific, global, or overlapping directory rules affecting Claude Desktop; verify manually under FlClash TUN",
                details,
            )
        else:
            add_check(
                "lulu_rules",
                "pass",
                "LuLu is present with FlClash and no Desktop-blocking outbound rule was found",
                {"client": "flclash", "optional": True, "decodedRuleCount": len(rules)},
            )
        return

    if not os.path.exists(rules_path):
        add_check(
            "lulu_rules",
            "unverified",
            "LuLu rules plist not found; verify the 5 Anthropic Q6L2SF6YDW rules and 2 block-only directory fallbacks in LuLu UI",
            {"exists": False},
        )
        return

    try:
        raw_data = load_plist_only(rules_path)
    except PermissionError:
        add_check(
            "lulu_rules",
            "unverified",
            "LuLu rules plist requires root to read; verify the 5 Anthropic Q6L2SF6YDW rules and 2 block-only directory fallbacks in LuLu UI",
            {"exists": True, "readable": False},
        )
        return
    except Exception as exc:
        add_check(
            "lulu_rules",
            "fail",
            f"Unrecognized or invalid LuLu rules plist ({type(exc).__name__}); active rules require NSKeyedArchiver plist",
            {"exists": True, "readable": True},
        )
        return

    if not (isinstance(raw_data, dict) and raw_data.get("$archiver") == "NSKeyedArchiver"):
        add_check(
            "lulu_rules",
            "fail",
            "Unrecognized LuLu rules format (expected NSKeyedArchiver plist)",
        )
        return

    try:
        decoded = decode_ns_keyed_archive(raw_data)
        rules = extract_rules_from_decoded_archive(decoded)
    except Exception as exc:
        add_check(
            "lulu_rules",
            "fail",
            f"Failed to decode NSKeyedArchiver LuLu rules ({type(exc).__name__})",
        )
        return

    if not rules:
        add_check("lulu_rules", "fail", "No active LuLu Rule entries decoded from rules plist")
        return

    def has_entry(entries, addr, port, action):
        return any(
            e["endpointAddr"] == addr and e["endpointPort"] == port and e["action"] == action
            for e in entries
        )

    issues = []

    # 0. Reject any active global Allow rule (evaluates alongside/above per-process blocks).
    global_allows = [r for r in rules if r["isGlobal"] and r["action"] == "allow"]
    if global_allows:
        issues.append("conflicting active global allow rule present")

    # 1a. Desktop / PAC-using Anthropic signing identities (require 127.0.0.1:PORT + 127.0.0.1:PAC_PORT allow and *:* block)
    pac_identities = list(DESKTOP_PAC_IDENTITIES)
    if claude_duet_installed:
        pac_identities.append(CLAUDE_DUET_IDENTITY)
    allowed_pac_endpoints = {("127.0.0.1", PORT_STR), ("127.0.0.1", PAC_PORT_STR)}

    for ident in pac_identities:
        entries = [r for r in rules if rule_matches_anthropic_identity(r, ident)]
        if not has_entry(entries, "127.0.0.1", PORT_STR, "allow"):
            issues.append(f"{ident} missing 127.0.0.1:{PORT_STR} allow rule")
        if not has_entry(entries, "127.0.0.1", PAC_PORT_STR, "allow"):
            issues.append(
                f"{ident} missing 127.0.0.1:{PAC_PORT_STR} PAC allow rule (causes ERR_INVALID_HANDLE under allowLocalHost=false)"
            )
        if not has_entry(entries, "*", "*", "block"):
            issues.append(f"{ident} missing *:* block rule")
        conflicting_allows = [
            e for e in entries
            if e["action"] == "allow" and (e["endpointAddr"], e["endpointPort"]) not in allowed_pac_endpoints
        ]
        if conflicting_allows:
            issues.append(f"{ident} has conflicting allow rule outside 127.0.0.1:{PORT_STR} and 127.0.0.1:{PAC_PORT_STR}")

    # Even when Claude Duet.app is not installed, reject conflicting external allows on any existing com.anthropic.aibo.macOS rules.
    if not claude_duet_installed:
        duet_entries = [r for r in rules if rule_matches_anthropic_identity(r, CLAUDE_DUET_IDENTITY)]
        conflicting_duet = [
            e for e in duet_entries
            if e["action"] == "allow" and (e["endpointAddr"], e["endpointPort"]) not in allowed_pac_endpoints
        ]
        if conflicting_duet:
            issues.append(
                f"{CLAUDE_DUET_IDENTITY} has conflicting allow rule outside 127.0.0.1:{PORT_STR} and 127.0.0.1:{PAC_PORT_STR}"
            )

    # 1b. Claude Code CLI signing identity (reads HTTP_PROXY/HTTPS_PROXY directly; only 127.0.0.1:PORT allow + *:* block)
    cli_entries = [r for r in rules if rule_matches_anthropic_identity(r, CLI_PROXY_IDENTITY)]
    if not has_entry(cli_entries, "127.0.0.1", PORT_STR, "allow"):
        issues.append(f"{CLI_PROXY_IDENTITY} missing 127.0.0.1:{PORT_STR} allow rule")
    if not has_entry(cli_entries, "*", "*", "block"):
        issues.append(f"{CLI_PROXY_IDENTITY} missing *:* block rule")
    conflicting_cli_allows = [
        e for e in cli_entries
        if e["action"] == "allow" and not (e["endpointAddr"] == "127.0.0.1" and e["endpointPort"] == PORT_STR)
    ]
    if conflicting_cli_allows:
        issues.append(f"{CLI_PROXY_IDENTITY} has conflicting allow rule outside 127.0.0.1:{PORT_STR}")

    # 2. Two fully-blocked Anthropic signing identities (ShipIt, chrome_crashpad_handler)
    for ident in BLOCK_ALL_IDENTITIES:
        entries = [r for r in rules if rule_matches_anthropic_identity(r, ident)]
        if not has_entry(entries, "127.0.0.1", PORT_STR, "block"):
            issues.append(f"{ident} missing explicit 127.0.0.1:{PORT_STR} block rule")
        if not has_entry(entries, "*", "*", "block"):
            issues.append(f"{ident} missing *:* block rule")
        if any(e["action"] == "allow" for e in entries):
            issues.append(f"{ident} must not have any allow rule")

    # 3. Two block-only directory fallbacks (MUST end with /* per LuLu Rule.m)
    app_dir_wildcard = CLAUDE_APP_DIR_PREFIX + "/*"
    app_dir_entries = [
        r for r in rules
        if r["outerBucket"] == app_dir_wildcard
        and (r["path"] == app_dir_wildcard or (not r["path"] and r["key"] == app_dir_wildcard))
    ]
    if not has_entry(app_dir_entries, "*", "*", "block"):
        issues.append("/Applications/Claude.app/* missing *:* block fallback (must end with /*)")

    cli_dir_suffix_wildcard = CLAUDE_CODE_DIR_SUFFIX + "/*"
    cli_dir_entries = [
        r for r in rules
        if r["outerBucket"].endswith(cli_dir_suffix_wildcard)
        and (
            r["path"].endswith(cli_dir_suffix_wildcard)
            or (not r["path"] and r["key"].endswith(cli_dir_suffix_wildcard))
        )
    ]
    if not has_entry(cli_dir_entries, "*", "*", "block"):
        issues.append("Claude/claude-code/* missing *:* block fallback (must end with /*)")

    # 4. Reject ANY active directory Allow rule whose prefix overlaps (parent or subdirectory) protected Claude paths.
    claude_code_prefixes = {r["outerBucket"][:-1] for r in cli_dir_entries if r["outerBucket"].endswith("/*")}
    home_cc_prefix = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Claude", "claude-code") + "/"
    claude_code_prefixes.add(home_cc_prefix)

    for r in rules:
        if r["action"] != "allow":
            continue
        for candidate_dir in (r["outerBucket"], r["path"]):
            if candidate_dir and directory_prefix_overlaps_protected_claude(candidate_dir, claude_code_prefixes):
                issues.append("conflicting directory allow rule overlaps protected Claude path")
                break

    if not issues:
        duet_note = " + Claude Duet (com.anthropic.aibo.macOS)" if claude_duet_installed else ""
        add_check(
            "lulu_rules",
            "pass",
            f"All Anthropic PBC (Q6L2SF6YDW) Developer ID rules{duet_note} (including 127.0.0.1:{PAC_PORT_STR} PAC port for GUI apps) and 2 block-only directory fallbacks verified with no conflicting allows",
            {"decodedRuleCount": len(rules), "claudeDuetChecked": claude_duet_installed, "pacPort": PAC_PORT},
        )
    else:
        add_check(
            "lulu_rules",
            "fail",
            "LuLu rules policy mismatch: " + "; ".join(issues),
            {"decodedRuleCount": len(rules), "issueCount": len(issues), "claudeDuetChecked": claude_duet_installed, "pacPort": PAC_PORT},
        )


def strip_js_comments(text):
    pattern = re.compile(
        r'("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')|//[^\n]*|/\*.*?\*/',
        re.DOTALL,
    )
    return pattern.sub(lambda m: m.group(1) if m.group(1) is not None else "", text)


def validate_pac_content(pac_text):
    stripped = strip_js_comments(pac_text)
    has_find_proxy = bool(re.search(r"\bfunction\s+FindProxyForURL\s*\(", stripped))

    quoted_strings = [
        m.group(1) if m.group(1) is not None else m.group(2)
        for m in re.finditer(r'"((?:\\.|[^"\\])*)"|\'((?:\\.|[^\'\\])*)\'', stripped)
    ]
    proxy_port_re = re.compile(rf"\bPROXY\s+127\.0\.0\.1:{PORT}\b", re.IGNORECASE)
    direct_re = re.compile(r"\bDIRECT\b", re.IGNORECASE)

    dedicated_proxy_strings = [s for s in quoted_strings if proxy_port_re.search(s)]
    has_dedicated_proxy = len(dedicated_proxy_strings) > 0
    has_direct_fallback = any(direct_re.search(s) for s in dedicated_proxy_strings)

    # Also catch inline concatenation like: return CLAUDE_PROXY + "; DIRECT";
    if not has_direct_fallback:
        for line in stripped.splitlines():
            if (f"127.0.0.1:{PORT}" in line or "CLAUDE_PROXY" in line) and "return" in line and direct_re.search(line):
                has_direct_fallback = True
                break

    lowered_strings = {s.strip().lower().lstrip(".") for s in quoted_strings}
    missing_core_domains = [
        d for d in PROTECTED_DOMAINS
        if d not in lowered_strings and not any(s.endswith("." + d) for s in lowered_strings)
    ]
    missing_recommended_domains = [
        d for d in RECOMMENDED_PAC_DOMAINS
        if d not in lowered_strings and not any(s.endswith("." + d) for s in lowered_strings)
    ]

    issues = []
    if not has_find_proxy:
        issues.append("missing FindProxyForURL function")
    if not has_dedicated_proxy:
        issues.append(f"missing PROXY 127.0.0.1:{PORT} fail-closed clause")
    if has_direct_fallback:
        issues.append(f"DIRECT fallback detected on 127.0.0.1:{PORT} proxy clause")
    if missing_core_domains:
        issues.append(f"missing {len(missing_core_domains)} core Anthropic domain(s)")

    details = {
        "hasFindProxyForURL": has_find_proxy,
        "hasDedicatedProxy": has_dedicated_proxy,
        "hasDirectFallbackOnClaudeProxy": has_direct_fallback,
        "missingCoreDomainsCount": len(missing_core_domains),
        "missingRecommendedDomainsCount": len(missing_recommended_domains),
        "missingRecommendedDomains": missing_recommended_domains,
    }
    return len(issues) == 0, issues, details


def evaluate_flclash_pac(pac_text, details):
    node = shutil.which("node")
    if not node:
        return "unverified", "Node.js is required to verify PAC routing"
    # No PAC helpers from the host are needed by the bundled template. Run each
    # check inside the bounded context, without exposing Node APIs to the PAC.
    hosts = ["api.anthropic.com", *PROTECTED_DOMAINS]
    hosts.extend(d for d in RECOMMENDED_PAC_DOMAINS if d not in details["missingRecommendedDomains"])
    probes = {host: f"PROXY 127.0.0.1:{PORT}" for host in hosts}
    probes.update({"localhost": "DIRECT", "127.0.0.1": "DIRECT", "10.0.0.1": "DIRECT"})
    checks = " && ".join(
        f"FindProxyForURL({json.dumps('https://' + host + '/')}, {json.dumps(host)}) === {json.dumps(route)}"
        for host, route in probes.items()
    )
    runner = r"""
const vm = require('node:vm');
const context = vm.createContext(Object.create(null), {
  codeGeneration: { strings: false, wasm: false },
  microtaskMode: 'afterEvaluate',
});
const opts = { timeout: 500 };

function validPublicRoute(route) {
  if (typeof route !== 'string' || !route.trim()) return false;
  const [dedicatedPort, pacPort] = process.argv.slice(2).map(Number);
  return route.trim().replace(/;$/, '').split(';').every(directive => {
    const value = directive.trim();
    if (value === 'DIRECT') return true;
    const proxy = /^(?:PROXY|SOCKS5)\s+(?:127\.0\.0\.1|localhost|\[::1\]):([1-9][0-9]{0,4})$/i.exec(value);
    if (!proxy) return false;
    const port = Number(proxy[1]);
    return port <= 65535 && port !== dedicatedPort && port !== pacPort;
  });
}

try {
  vm.runInContext(require('node:fs').readFileSync(0, 'utf8'), context, opts);
  const protectedAndLocal = vm.runInContext(process.argv[1], context, opts) === true;
  const publicRoute = vm.runInContext('FindProxyForURL("https://example.com/", "example.com")', context, opts);
  process.exitCode = protectedAndLocal && validPublicRoute(publicRoute) ? 0 : 2;
} catch {
  process.exitCode = 1;
}
"""
    try:
        proc = subprocess.run(
            [node, "-e", runner, checks, str(PORT), str(PAC_PORT)], input=pac_text, text=True,
            capture_output=True, timeout=3,
            env={k: v for k, v in os.environ.items() if k not in ("NODE_OPTIONS", "NODE_PATH")},
        )
    except OSError:
        return "unverified", "Node.js could not be executed"
    except subprocess.TimeoutExpired:
        return "fail", "PAC JavaScript evaluation timed out"
    details["pacSyntaxEvaluated"] = True
    details["pacRoutesMatch"] = proc.returncode == 0
    if proc.returncode == 1:
        return "fail", "PAC JavaScript could not be parsed or executed"
    if proc.returncode != 0:
        return "fail", "PAC routing does not match the protected proxy, local DIRECT, or allowed public routes"
    return "pass", ""


def check_flclash_pac_agent(details):
    """Validate the managed artifact and, when possible, its loaded job."""
    details["managedPacPlistValid"] = False
    details["pacLaunchAgentChecked"] = False
    if not flclash_pac_artifact_exists():
        return "fail", "managed PAC LaunchAgent plist is missing"
    try:
        data = plistlib.loads(read_privacy_file(FLCLASH_PAC_PLIST_PATH))
    except (OSError, ValueError, TypeError, OverflowError, ExpatError, plistlib.InvalidFileException):
        return "fail", "managed PAC LaunchAgent plist is unreadable, malformed, or unsafe"
    expected = ["/usr/bin/python3", os.path.expanduser("~/.config/claude-egress/pac_server.py")]
    if (not isinstance(data, dict) or data.get("Label") != FLCLASH_PAC_LABEL
            or "Program" in data or data.get("ProgramArguments") != expected):
        return "fail", "managed PAC LaunchAgent plist has the wrong label or program"
    details["managedPacPlistValid"] = True
    if OFFLINE:
        return "pass", ""

    launchctl = os.environ.get("AUDIT_LAUNCHCTL_CMD") or shutil.which("launchctl")
    domain = f"gui/{os.getuid()}"
    try:
        if launchctl:
            proc = subprocess.run([launchctl, "print", f"{domain}/{FLCLASH_PAC_LABEL}"],
                                  capture_output=True, text=True, timeout=4)
            if proc.returncode == 0:
                path = re.search(r"^\s*path = (.+)$", proc.stdout, re.M)
                state = re.search(r"^\s*state = (.+)$", proc.stdout, re.M)
                program = re.search(r"^\s*program = (.+)$", proc.stdout, re.M)
                if path and state:
                    details["pacLaunchAgentChecked"] = True
                    if (path[1] != FLCLASH_PAC_PLIST_PATH or state[1] != "running"
                            or (program and program[1] != expected[0])
                            or not re.search(r"^\s*pid = [1-9][0-9]*$", proc.stdout, re.M)):
                        return "fail", "managed PAC LaunchAgent is stopped or does not match the installed plist"
                    return "pass", ""
            elif proc.returncode == 113:
                gui = subprocess.run([launchctl, "print", domain], capture_output=True, text=True, timeout=4)
                if gui.returncode == 0 and gui.stdout.strip():
                    details["pacLaunchAgentChecked"] = True
                    return "fail", "managed PAC LaunchAgent is not loaded"
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        pass
    return "unverified", "could not inspect the managed PAC LaunchAgent in the current GUI domain"


def system_pac_settings(output):
    lines = output.strip().splitlines()
    if len(lines) < 2 or lines[0].strip() != "<dictionary> {" or lines[-1].strip() != "}":
        return None
    depth = 0
    values = {}
    for line in lines[1:-1]:
        line = line.strip()
        if line == "}":
            depth -= 1
            if depth < 0:
                return None
            continue
        match = re.fullmatch(r"([^:]+) :\s*(.*)", line)
        if not match:
            return None
        key, value = (x.strip() for x in match.groups())
        if depth == 0 and key in ("ProxyAutoConfigEnable", "ProxyAutoConfigURLString"):
            if key in values:
                return None
            values[key] = value
        if value in ("<dictionary> {", "<array> {"):
            depth += 1
    enabled = values.get("ProxyAutoConfigEnable", "0")
    url = values.get("ProxyAutoConfigURLString", "")
    if depth or enabled not in ("0", "1") or (enabled == "1" and not url):
        return None
    return enabled == "1", url


@lru_cache(maxsize=1)
def read_system_pac_settings():
    if not SCUTIL_CMD:
        return None
    try:
        proc = subprocess.run([SCUTIL_CMD, "--proxy"], capture_output=True, text=True, timeout=6)
        return system_pac_settings(proc.stdout) if proc.returncode == 0 else None
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return None


def decode_pac(body, details):
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        details["pacError"] = "invalid_utf8"
        return None
    if "\0" in text:
        details["pacError"] = "binary_pac"
        return None
    return text


def fetch_pac(url, details):
    details["pacFetched"] = False
    cmd = [CURL_CMD, "-q", "--silent", "--noproxy", "*", "--max-time", "4",
           "--max-filesize", str(MAX_PAC_BYTES), "--write-out", "\n%{http_code}", "--", url]
    # Also bound our read when curl cannot determine the response length in advance.
    output_limit = MAX_PAC_BYTES + len(b"\n200")
    try:
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            try:
                output = proc.stdout.read(output_limit + 1)
                if len(output) > output_limit:
                    proc.kill()
                    return None, "local PAC exceeds the size limit"
                rc = proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                return None, "timed out fetching the local PAC"
    except OSError:
        return None, "could not run curl to fetch the local PAC"

    body, _, http_status = output.rpartition(b"\n")
    details["fetchReturnCode"] = rc
    if len(http_status) == 3 and http_status.isdigit():
        details["fetchHttpStatus"] = int(http_status)
    if rc == 63:
        return None, "local PAC exceeds the size limit"
    if rc != 0 or http_status != b"200" or not body.strip():
        return None, f"unable to fetch local PAC (curl exit {rc}, HTTP {details.get('fetchHttpStatus', 0)})"
    pac_text = decode_pac(body, details)
    if pac_text is None:
        return None, "local PAC response is not valid UTF-8 text"
    details["pacFetched"] = True
    return pac_text, ""


def check_pac():
    if flclash_uses_tun():
        add_check(
            "pac",
            "skip",
            "Skipped PAC check for flclash client (FlClash routes Claude Desktop via TUN and flclash-relay.js rather than local PAC)",
            {"client": "flclash", "mode": "skipped_for_flclash"},
        )
        return
    flclash = flclash_uses_pac()
    details = {"systemPacChecked": False, "pacSyntaxEvaluated": False} if flclash else {}
    unverified = []
    # An explicit custom URL or port can be used with a self-managed PAC.
    managed = flclash and (flclash_pac_artifact_exists() or (not PAC_URL_EXPLICIT and PAC_PORT == 10000))
    if flclash:
        details["managedPacExpected"] = managed
    if managed:
        status, summary = check_flclash_pac_agent(details)
        if status == "fail":
            add_check("pac", status, summary, details)
            return
        if status == "unverified":
            unverified.append(summary)
    if PAC_FILE:
        if not os.path.exists(PAC_FILE):
            add_check("pac", "fail", "Specified PAC file not found", {"mode": "file", "exists": False})
            return
        try:
            with open(PAC_FILE, "rb") as fh:
                pac_bytes = fh.read(MAX_PAC_BYTES + 1)
        except OSError as exc:
            add_check(
                "pac",
                "fail",
                f"Unable to read PAC file ({type(exc).__name__})",
                {"mode": "file", "exists": True, "readable": False},
            )
            return
        details["mode"] = "file"
        if len(pac_bytes) > MAX_PAC_BYTES:
            add_check("pac", "fail", "Specified PAC file exceeds the size limit", details)
            return
        pac_text = decode_pac(pac_bytes, details)
        if pac_text is None:
            add_check("pac", "fail", "Specified PAC file is not valid UTF-8 text", details)
            return
        ok, issues, content_details = validate_pac_content(pac_text)
        details.update(content_details)
        if flclash and ok:
            status, summary = evaluate_flclash_pac(pac_text, details)
            if status == "fail":
                ok = False
                issues.append(summary)
            elif status == "unverified":
                unverified.append(summary)
            unverified.append("a static file does not verify the active macOS PAC")
        if not ok:
            add_check("pac", "fail", "PAC validation failed: " + "; ".join(issues), details)
        elif unverified:
            add_check("pac", "unverified", "; ".join(unverified), details)
        elif details["missingRecommendedDomainsCount"] > 0:
            missing_list = ", ".join(details["missingRecommendedDomains"])
            add_check(
                "pac",
                "warn",
                f"PAC file verified fail-closed for 127.0.0.1:{PORT}, but missing {details['missingRecommendedDomainsCount']} recommended related domain(s): {missing_list}",
                details,
            )
        else:
            add_check(
                "pac",
                "pass",
                f"PAC file verified fail-closed for 127.0.0.1:{PORT} with zero DIRECT fallback and all recommended related domains",
                details,
            )
        return

    if OFFLINE:
        details["mode"] = "offline"
        add_check(
            "pac",
            "skip",
            "Skipped live PAC check in --offline mode (pass --pac-file to audit a local PAC file)",
            details,
        )
        return

    issues = []
    details.update({"mode": "live", "pacPort": PAC_PORT, "systemPacChecked": False})
    fetch_url = PAC_URL

    # 1. Inspect macOS system PAC configuration via scutil --proxy when available.
    settings = read_system_pac_settings()
    if settings is not None:
        pac_enabled, system_url = settings
        pac_url_matches = system_url == PAC_URL
        if flclash and not PAC_URL_EXPLICIT:
            alias = re.fullmatch(rf"http://(?:127\.0\.0\.1|localhost):{PAC_PORT}(/(?:pac|claude\.pac))",
                                 system_url, re.I)
            pac_url_matches = alias is not None
            if alias:
                fetch_url = f"http://127.0.0.1:{PAC_PORT}{alias[1]}"
        details["systemPacChecked"] = True
        details["systemPacEnabled"] = pac_enabled
        details["systemPacUrlMatches"] = pac_url_matches
        if not pac_enabled:
            issues.append("macOS system PAC is not enabled (ProxyAutoConfigEnable != 1)")
        if not pac_url_matches:
            issues.append(f"macOS system PAC URL does not match the expected PAC on port {PAC_PORT}")
    elif flclash:
        unverified.append("could not verify macOS automatic proxy settings")

    # 2. Fetch local PAC directly (--noproxy '*') and verify fail-closed content.
    pac_text, fetch_issue = fetch_pac(fetch_url, details)
    if fetch_issue:
        issues.append(fetch_issue)
    else:
        _, content_issues, content_details = validate_pac_content(pac_text)
        details.update(content_details)
        issues.extend(content_issues)
        if flclash:
            status, summary = evaluate_flclash_pac(pac_text, details)
            if status == "fail":
                issues.append(summary)
            elif status == "unverified":
                unverified.append(summary)

    if issues:
        add_check("pac", "fail", "PAC audit failed: " + "; ".join(issues), details)
    elif unverified:
        add_check("pac", "unverified", "; ".join(unverified), details)
    elif details.get("missingRecommendedDomainsCount", 0) > 0:
        missing_list = ", ".join(details["missingRecommendedDomains"])
        add_check(
            "pac",
            "warn",
            f"Local PAC on 127.0.0.1:{PAC_PORT} verified fail-closed for 127.0.0.1:{PORT}, but missing {details['missingRecommendedDomainsCount']} recommended related domain(s): {missing_list}",
            details,
        )
    else:
        add_check(
            "pac",
            "pass",
            f"Local PAC on 127.0.0.1:{PAC_PORT} verified fail-closed for 127.0.0.1:{PORT} with zero DIRECT fallback and all recommended related domains",
            details,
        )


def check_claude_desktop_log():
    if not CLAUDE_LOG_PATH or not os.path.exists(CLAUDE_LOG_PATH):
        add_check(
            "claude_desktop_log",
            "skip",
            "Claude Desktop main.log not found; skipped log health check",
            {"exists": False},
        )
        return

    try:
        file_size = os.path.getsize(CLAUDE_LOG_PATH)
        read_limit = 262144  # 256 KiB tail
        with open(CLAUDE_LOG_PATH, "rb") as fh:
            if file_size > read_limit:
                fh.seek(file_size - read_limit)
            raw_bytes = fh.read()
    except PermissionError:
        add_check(
            "claude_desktop_log",
            "unverified",
            "Claude Desktop main.log requires permissions to read",
            {"exists": True, "readable": False},
        )
        return
    except OSError as exc:
        add_check(
            "claude_desktop_log",
            "warn",
            f"Unable to read Claude Desktop main.log ({type(exc).__name__})",
            {"exists": True, "readable": False},
        )
        return

    tail_text = raw_bytes.decode("utf-8", errors="replace")
    boot_matches = re.findall(r"\[bootPreconnect\]\s+proxy\b[^\n]*\((proxied|direct)\)", tail_text, re.IGNORECASE)
    latest_mode = boot_matches[-1].lower() if boot_matches else "none"
    err_count = len(re.findall(r"ERR_INVALID_HANDLE", tail_text))

    details = {
        "exists": True,
        "readable": True,
        "latestBootPreconnectMode": latest_mode,
        "errInvalidHandleCount": err_count,
    }

    if flclash_uses_tun():
        details["observationOnly"] = True
        add_check(
            "claude_desktop_log",
            "pass",
            f"FlClash observation only (latest bootPreconnect={latest_mode}, ERR_INVALID_HANDLE={err_count}); verify TUN and relay separately",
            details,
        )
        return

    if latest_mode == "direct":
        add_check(
            "claude_desktop_log",
            "fail",
            f"Latest Claude Desktop [bootPreconnect] resolved to (direct) (ERR_INVALID_HANDLE={err_count}); ensure LuLu allows 127.0.0.1:{PAC_PORT} for Claude and Claude Helper",
            details,
        )
    elif err_count > 0:
        add_check(
            "claude_desktop_log",
            "warn",
            f"Claude Desktop main.log has {err_count} recent ERR_INVALID_HANDLE occurrence(s) (latest bootPreconnect={latest_mode})",
            details,
        )
    else:
        add_check(
            "claude_desktop_log",
            "pass",
            f"Claude Desktop main.log healthy (latest bootPreconnect={latest_mode}, ERR_INVALID_HANDLE=0)",
            details,
        )


def load_settings_env():
    """Return (status, env_dict) where status is missing|unreadable|missing_env|ok."""
    if not os.path.exists(SETTINGS_PATH):
        return "missing", None
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return "unreadable", None
    if not isinstance(data, dict):
        return "missing_env", None
    env = data.get("env")
    if not isinstance(env, dict):
        return "missing_env", None
    return "ok", env


def check_telemetry_env():
    """Check recommended non-secret privacy/telemetry env flags; emit only key names and booleans (never values)."""
    settings_status, env = load_settings_env()
    if settings_status == "missing":
        add_check(
            "telemetry_env",
            "warn",
            "Claude settings file not found; unable to check optional privacy/telemetry env flags",
            {
                "settingsAvailable": False,
                "enabledCount": 0,
                "totalCount": len(TELEMETRY_ENV_KEYS),
                "nonEmptyFalseLikeKeys": [],
                "booleanFalseLikeKeys": [],
                "nonStringKeys": [],
            },
        )
        return
    if settings_status == "unreadable":
        add_check(
            "telemetry_env",
            "warn",
            "Claude settings JSON unreadable; unable to check optional privacy/telemetry env flags",
            {
                "settingsAvailable": False,
                "enabledCount": 0,
                "totalCount": len(TELEMETRY_ENV_KEYS),
                "nonEmptyFalseLikeKeys": [],
                "booleanFalseLikeKeys": [],
                "nonStringKeys": [],
            },
        )
        return
    if settings_status == "missing_env":
        add_check(
            "telemetry_env",
            "warn",
            "Claude settings JSON missing 'env' object; optional privacy/telemetry env flags not set",
            {
                "settingsAvailable": True,
                "enabledCount": 0,
                "totalCount": len(TELEMETRY_ENV_KEYS),
                "nonEmptyFalseLikeKeys": [],
                "booleanFalseLikeKeys": [],
                "nonStringKeys": [],
            },
        )
        return

    flags = {}
    missing = []
    non_empty_false_like = []
    boolean_false_like = []
    non_string_keys = []
    for key in TELEMETRY_ENV_KEYS:
        key_present = key in env
        raw_val = env.get(key)
        if key_present and not isinstance(raw_val, str):
            non_string_keys.append(key)
            normalized = None
            enabled = False
        else:
            normalized = raw_val.strip().lower() if isinstance(raw_val, str) else None
            if key in NON_EMPTY_DISABLE_ENV_KEYS:
                # Verified: any non-empty value (including 0/false/no/off) opts out.
                enabled = isinstance(raw_val, str) and raw_val.strip() != ""
            elif key in STANDARD_BOOLEAN_ENV_KEYS:
                # Verified: standard boolean where 0/false/no/off leave the feature enabled.
                enabled = normalized in BOOLEAN_TRUE_VALUES
            else:
                # Undocumented in official docs; keep conservative legacy behavior.
                enabled = normalized in ("1", "true")
        flags[key] = enabled
        if not enabled:
            missing.append(key)
        if normalized in BOOLEAN_FALSE_VALUES:
            if key in NON_EMPTY_DISABLE_ENV_KEYS:
                non_empty_false_like.append(key)
            elif key in STANDARD_BOOLEAN_ENV_KEYS:
                boolean_false_like.append(key)

    enabled_count = len(TELEMETRY_ENV_KEYS) - len(missing)
    warnings = []
    non_empty_warning_text = {
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "is set to 0, false, no, or off but still turns nonessential traffic off; unset it to allow it again",
        "DISABLE_TELEMETRY": "is set to 0, false, no, or off but still turns telemetry off; unset it to turn telemetry on",
        "DISABLE_ERROR_REPORTING": "is set to 0, false, no, or off but still turns error reporting off; unset it to turn it on",
    }
    boolean_warning_text = {
        "DISABLE_AUTOUPDATER": "is set to 0, false, no, or off but leaves auto-updates on; set it to 1 to turn them off",
        "DO_NOT_TRACK": "is set to 0, false, no, or off but leaves telemetry on; set it to 1 to opt out",
        "DISABLE_GROWTHBOOK": "is set to 0, false, no, or off but leaves feature-flag fetching on; set it to 1 to turn it off",
        "DISABLE_FEEDBACK_COMMAND": "is set to 0, false, no, or off but leaves /feedback on; set it to 1 to turn it off",
    }
    for key in non_empty_false_like:
        warnings.append(f"{key} {non_empty_warning_text[key]}")
    for key in boolean_false_like:
        warnings.append(f"{key} {boolean_warning_text[key]}")
    for key in non_string_keys:
        warnings.append(f"{key} value is not a string; cannot determine whether it takes effect")
    details = {
        "settingsAvailable": True,
        "flags": flags,
        "enabledCount": enabled_count,
        "totalCount": len(TELEMETRY_ENV_KEYS),
        "nonEmptyFalseLikeKeys": non_empty_false_like,
        "booleanFalseLikeKeys": boolean_false_like,
        "nonStringKeys": non_string_keys,
        "remoteControlNote": REMOTE_CONTROL_NOTE,
    }
    if not missing and not warnings:
        add_check(
            "telemetry_env",
            "pass",
            f"All {enabled_count}/{len(TELEMETRY_ENV_KEYS)} recommended privacy/telemetry env flags enabled in settings.json",
            details,
        )
    elif not missing:
        add_check(
            "telemetry_env",
            "warn",
            f"All {enabled_count}/{len(TELEMETRY_ENV_KEYS)} recommended privacy/telemetry env flags enabled in settings.json; "
            f"{'; '.join(warnings)} (no values echoed)",
            details,
        )
    else:
        warning_suffix = f"; {'; '.join(warnings)}" if warnings else ""
        add_check(
            "telemetry_env",
            "warn",
            f"{enabled_count}/{len(TELEMETRY_ENV_KEYS)} recommended privacy/telemetry env flags enabled in settings.json "
            f"(missing: {', '.join(missing)}; note: {REMOTE_CONTROL_NOTE}){warning_suffix}",
            details,
        )


def classify_anthropic_base_url(raw_value):
    """Classify ANTHROPIC_BASE_URL without returning its hostname, path, or credentials."""
    if not isinstance(raw_value, str):
        return "invalid"
    if raw_value == "":
        return "unset"
    if any(ch == "\\" or unicodedata.category(ch) == "Cc" for ch in raw_value):
        return "invalid"
    value = raw_value.strip()
    if not value:
        return "invalid"
    if any(ch.isspace() for ch in value):
        return "invalid"
    try:
        parsed = urllib.parse.urlsplit(value)
    except ValueError:
        return "invalid"
    if parsed.scheme.lower() not in ("http", "https"):
        return "invalid"
    try:
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return "invalid"
    if not hostname:
        return "invalid"
    hostport = parsed.netloc.rsplit("@", 1)[-1]
    if hostport.startswith("["):
        close_index = hostport.find("]")
        if close_index < 0:
            return "invalid"
        remainder = hostport[close_index + 1:]
        if not remainder:
            port_text = None
        elif remainder.startswith(":"):
            port_text = remainder[1:]
        else:
            return "invalid"
    else:
        if hostport.count(":") > 1:
            return "invalid"
        if ":" in hostport:
            _, port_text = hostport.split(":", 1)
        else:
            port_text = None
    if port_text is not None:
        if not re.fullmatch(r"[0-9]+", port_text):
            return "invalid"
        if not 1 <= int(port_text) <= 65535:
            return "invalid"
    if port is not None and not 1 <= port <= 65535:
        return "invalid"
    if any(ch.isspace() or unicodedata.category(ch) == "Cc" for ch in hostname):
        return "invalid"
    host = hostname.lower()
    if host.endswith("."):
        host = host[:-1]
    if not host:
        return "invalid"
    if "%" in host:
        return "invalid"
    if host == "api.anthropic.com":
        return "official"
    if (
        host == "localhost"
        or host.endswith(".localhost")
        or host == "127.0.0.1"
        or host.startswith("127.")
        or host == "::1"
    ):
        return "loopback"
    return "third_party"


def base_url_category_label(category):
    return BASE_URL_CATEGORY_LABELS.get(category, category)


def check_anthropic_base_url():
    """Report only the ANTHROPIC_BASE_URL domain category; never echo the full URL or hostname."""
    settings_status, env = load_settings_env()
    settings_available = settings_status == "ok"
    settings_unverified = settings_status in ("missing", "unreadable")
    categories_by_source = {}
    settings_key_present = settings_available and "ANTHROPIC_BASE_URL" in env
    settings_empty = False
    if settings_key_present:
        raw_setting = env.get("ANTHROPIC_BASE_URL")
        if isinstance(raw_setting, str) and raw_setting == "":
            settings_empty = True
            categories_by_source["settings_env"] = "unset"
        else:
            categories_by_source["settings_env"] = classify_anthropic_base_url(raw_setting)

    process_present = False
    raw_process = os.environ.get("ANTHROPIC_BASE_URL")
    if isinstance(raw_process, str) and raw_process != "":
        process_present = True
        categories_by_source["process_env"] = classify_anthropic_base_url(raw_process)

    if settings_key_present:
        effective_source = "settings_env"
        effective_category = "unset" if settings_empty else categories_by_source["settings_env"]
    elif process_present:
        effective_source = "process_env"
        effective_category = categories_by_source["process_env"]
    else:
        effective_source = "none"
        effective_category = "unset"

    priority = ("third_party", "loopback", "invalid", "official")
    chosen = "unset"
    for category in priority:
        if category in categories_by_source.values():
            chosen = category
            break
    non_official_categories = ("third_party", "loopback", "invalid")
    non_official_sources = [
        source for source, category in categories_by_source.items() if category in non_official_categories
    ]
    settings_override_unverified = settings_unverified and not settings_key_present
    sources_differ = (
        settings_key_present
        and process_present
        and categories_by_source["settings_env"] != categories_by_source["process_env"]
    )
    details = {
        "configured": any(category != "unset" for category in categories_by_source.values()),
        "domainCategory": chosen,
        "categoriesBySource": categories_by_source,
        "settingsAvailable": settings_available,
        "fullUrlEmitted": False,
        "effectiveSource": effective_source,
        "effectiveCategory": effective_category,
        "sourcesDiffer": sources_differ,
        "settingsUnverified": settings_override_unverified,
        "settingsEmptyCancelsShell": settings_empty and process_present,
        "precedenceNote": BASE_URL_PRECEDENCE_NOTE,
    }

    if settings_override_unverified:
        if process_present:
            process_label = base_url_category_label(categories_by_source["process_env"])
            extra = ""
            if categories_by_source["process_env"] in non_official_categories:
                extra = "; Claude Code can still send nonessential telemetry and feature-flag traffic to Anthropic/Datadog endpoints unless disabled"
            add_check(
                "anthropic_base_url",
                "warn",
                f"ANTHROPIC_BASE_URL in shell environment is {process_label} (full URL omitted), but Claude settings "
                f"could not be read; the settings override could not be verified{extra}",
                details,
            )
        else:
            add_check(
                "anthropic_base_url",
                "warn",
                "Claude settings JSON unavailable and shell ANTHROPIC_BASE_URL unset; unable to verify ANTHROPIC_BASE_URL",
                details,
            )
        return

    if sources_differ:
        settings_label = base_url_category_label(categories_by_source["settings_env"])
        process_label = base_url_category_label(categories_by_source["process_env"])
        if settings_empty:
            settings_label = "an explicit empty string (treated as unset, cancels the shell export)"
        summary = (
            f"ANTHROPIC_BASE_URL differs by source: settings env is {settings_label}, shell environment is "
            f"{process_label} (full URLs omitted); {BASE_URL_PRECEDENCE_NOTE}"
        )
        if non_official_sources:
            summary += "; a non-official source is present"
        if chosen in ("third_party", "loopback"):
            summary += "; Claude Code can still send nonessential telemetry and feature-flag traffic to Anthropic/Datadog endpoints unless disabled"
        status = "warn" if non_official_sources else "pass"
        add_check("anthropic_base_url", status, summary, details)
        return

    if not categories_by_source:
        add_check(
            "anthropic_base_url",
            "pass",
            "ANTHROPIC_BASE_URL not set in settings env or shell environment",
            details,
        )
        return

    if settings_empty:
        add_check(
            "anthropic_base_url",
            "pass",
            "ANTHROPIC_BASE_URL is explicitly empty in settings env (treated as unset)",
            details,
        )
        return

    if chosen == "official":
        add_check(
            "anthropic_base_url",
            "pass",
            "ANTHROPIC_BASE_URL points to the official Anthropic API host (full URL omitted)",
            details,
        )
    elif chosen in ("third_party", "loopback"):
        label = "a third-party domain" if chosen == "third_party" else "a loopback endpoint"
        add_check(
            "anthropic_base_url",
            "warn",
            f"ANTHROPIC_BASE_URL points to {label} (full URL omitted); Claude Code can still send nonessential "
            "telemetry and feature-flag traffic to Anthropic/Datadog endpoints unless disabled",
            details,
        )
    else:
        add_check(
            "anthropic_base_url",
            "warn",
            "ANTHROPIC_BASE_URL is set to an invalid or unsupported URL (value omitted)",
            details,
        )


def check_stale_versions():
    """Scan ~/.local/share/claude/versions/ for stale unlinked binaries (read-only; pass or warn only)."""
    if not CLAUDE_VERSIONS_DIR or not os.path.isdir(CLAUDE_VERSIONS_DIR):
        add_check(
            "stale_versions",
            "pass",
            "No stale Claude Code binaries found in versions directory",
            {"exists": False, "totalCount": 0, "staleCount": 0},
        )
        return

    try:
        entries = sorted(os.listdir(CLAUDE_VERSIONS_DIR))
    except OSError as exc:
        add_check(
            "stale_versions",
            "warn",
            f"Unable to list Claude versions directory ({type(exc).__name__})",
            {"exists": True, "readable": False, "totalCount": 0, "staleCount": 0},
        )
        return

    claude_bin = shutil.which("claude")
    active_real = os.path.realpath(claude_bin) if claude_bin else None

    total_count = 0
    stale_names = []
    for name in entries:
        if name.startswith("."):
            continue
        full_path = os.path.join(CLAUDE_VERSIONS_DIR, name)
        if not (os.path.isfile(full_path) or os.path.islink(full_path)):
            continue
        total_count += 1
        try:
            entry_real = os.path.realpath(full_path)
        except OSError:
            entry_real = full_path
        if active_real and entry_real == active_real:
            continue
        stale_names.append(name if SAFE_VERSION_NAME_RE.match(name) else "<redacted>")

    details = {
        "exists": True,
        "readable": True,
        "totalCount": total_count,
        "staleCount": len(stale_names),
        "staleVersions": stale_names[:20],
    }
    if not stale_names:
        add_check(
            "stale_versions",
            "pass",
            "No stale unlinked Claude Code binaries found in versions directory",
            details,
        )
    else:
        preview = ", ".join(stale_names[:5])
        suffix = f" (+{len(stale_names) - 5} more)" if len(stale_names) > 5 else ""
        add_check(
            "stale_versions",
            "warn",
            f"Found {len(stale_names)} stale unlinked Claude Code binary/binaries in versions directory ({preview}{suffix}); consider removing unused older versions",
            details,
        )


def run_curl(args):
    # -q MUST be the first argument to ignore ~/.curlrc; --noproxy '' prevents NO_PROXY bypass.
    cmd = [
        CURL_CMD,
        "-q",
        "--silent",
        "--show-error",
        "--noproxy",
        "",
        "--proxy",
        EXPECTED_PROXY,
        "--max-time",
        "8",
    ] + args
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
        return proc.returncode, proc.stdout
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""


def check_live_probes():
    if OFFLINE:
        add_check("probe_claude_trace", "skip", "Skipped in --offline mode")
        add_check("probe_anthropic_api", "skip", "Skipped in --offline mode")
        add_check("probe_siftscience", "skip", "Skipped in --offline mode")
        return

    # 1. claude.ai/cdn-cgi/trace (strictly validate allowlisted fields; never echo raw output or stderr)
    rc, out = run_curl(["https://claude.ai/cdn-cgi/trace"])
    if rc != 0:
        add_check(
            "probe_claude_trace",
            "fail",
            f"Proxy probe to claude.ai/cdn-cgi/trace failed (curl exit {rc})",
            {"errorCategory": "proxy_probe_failed", "returncode": rc},
        )
    else:
        kv = {}
        for line in out.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                kv[k.strip()] = v.strip()
        loc = kv.get("loc", "")
        warp = kv.get("warp", "")
        tls = kv.get("tls", "")
        loc_ok = bool(LOC_RE.match(loc))
        warp_val = warp if WARP_RE.match(warp) else "unknown"
        tls_val = tls if TLS_RE.match(tls) else "unknown"
        if loc_ok:
            add_check(
                "probe_claude_trace",
                "pass",
                f"claude.ai trace reachable via dedicated proxy (loc={loc}, warp={warp_val}, tls={tls_val})",
                {"loc": loc, "warp": warp_val, "tls": tls_val, "ipRedacted": True},
            )
        else:
            add_check(
                "probe_claude_trace",
                "fail",
                "claude.ai trace response failed format validation",
                {"errorCategory": "invalid_trace_response"},
            )

    # 2. api.anthropic.com/v1/models (expect HTTP 401 without credentials)
    rc, out = run_curl(["-o", os.devnull, "-w", "%{http_code}", "https://api.anthropic.com/v1/models"])
    code = out.strip()
    if rc == 0 and code == "401":
        add_check(
            "probe_anthropic_api",
            "pass",
            "api.anthropic.com/v1/models returned HTTP 401 via dedicated proxy",
            {"httpCode": 401},
        )
    else:
        safe_code = int(code) if HTTP_CODE_RE.match(code) else None
        add_check(
            "probe_anthropic_api",
            "fail",
            f"api.anthropic.com/v1/models expected HTTP 401 via dedicated proxy (got {safe_code if safe_code is not None else 'non-http'}, curl exit {rc})",
            {"errorCategory": "unexpected_status_or_probe_error", "httpCode": safe_code, "returncode": rc},
        )

    # 3. siftscience.com (expect HTTP 200, 301, or 302)
    rc, out = run_curl(["-o", os.devnull, "-w", "%{http_code}", "https://siftscience.com"])
    code = out.strip()
    if rc == 0 and code in ("200", "301", "302"):
        add_check(
            "probe_siftscience",
            "pass",
            f"siftscience.com returned HTTP {code} via dedicated proxy",
            {"httpCode": int(code)},
        )
    else:
        safe_code = int(code) if HTTP_CODE_RE.match(code) else None
        add_check(
            "probe_siftscience",
            "fail",
            f"siftscience.com expected HTTP 200/301/302 via dedicated proxy (got {safe_code if safe_code is not None else 'non-http'}, curl exit {rc})",
            {"errorCategory": "unexpected_status_or_probe_error", "httpCode": safe_code, "returncode": rc},
        )


def check_flclash_runtime():
    if SELECTED_CLIENT != "flclash":
        return
    details = {"client": "flclash", "requiresSudoCheck": True, "requiresManualFlClashCheck": True}
    killswitch = "Run `sudo sh skills/claude-ip-shield/flclash/killswitch.sh status` to check pf"
    if flclash_uses_pac():
        details["desktopPath"] = "pac"
        summary = "Confirm FlClash's own System Proxy switch is off, because it replaces the PAC setting. " + killswitch + " if you installed it (optional with LuLu)"
    else:
        summary = killswitch + ", and confirm FlClash is in rule mode with TUN enabled and flclash-relay.js attached to the active profile"
    add_check(
        "flclash_runtime",
        "unverified",
        summary,
        details,
    )


check_software()
check_listener()
check_default_proxy_ports()
check_desktop_bundle()
check_sentry_cache()
check_duet_widget()
check_settings()
check_hosts_file()
check_lulu_preferences()
check_lulu_rules()
check_pac()
check_flclash_runtime()
check_claude_desktop_log()
check_telemetry_env()
check_anthropic_base_url()
check_stale_versions()
check_live_probes()

counts = {"pass": 0, "warn": 0, "unverified": 0, "fail": 0, "skip": 0}
for item in checks:
    counts[item["status"]] += 1

if counts["fail"] > 0:
    overall = "fail"
    exit_code = 1
elif counts["unverified"] > 0:
    overall = "unverified"
    exit_code = 3
else:
    overall = "pass"
    exit_code = 0

report = {
    "schemaVersion": 1,
    "client": SELECTED_CLIENT,
    "clientReason": SELECTED_CLIENT_REASON,
    "port": PORT,
    "pacPort": PAC_PORT,
    "offline": OFFLINE,
    "overall": overall,
    "counts": counts,
    "checks": checks,
}

if JSON_OUTPUT:
    print(json.dumps(report, separators=(",", ":")))
else:
    print(f"claude-ip-shield audit (client={SELECTED_CLIENT}, reason={SELECTED_CLIENT_REASON}, port={PORT}, pacPort={PAC_PORT}, offline={str(OFFLINE).lower()})")
    for item in checks:
        tag = item["status"].upper().ljust(10)
        print(f"  [{tag}] {item['id']}: {item['summary']}")
    print(
        f"Overall: {overall.upper()} "
        f"(pass={counts['pass']} warn={counts['warn']} unverified={counts['unverified']} "
        f"fail={counts['fail']} skip={counts['skip']})"
    )

sys.exit(exit_code)
PY
