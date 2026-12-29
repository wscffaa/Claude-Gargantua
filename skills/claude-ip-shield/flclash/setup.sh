#!/bin/bash
# FlClash Layer 1 setup: dedicated core, menu bar selector, separate browser, CLI proxy pinning.
# Usage: setup.sh check|install|uninstall|pac-install [FLCLASH_PORT]|pac-remove   (never needs sudo)
# Contributed by @lucasmen9527.
set -euo pipefail

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dir="$HOME/.config/claude-egress"
config="$dir/egress.yaml"
apps="$HOME/Applications"
agents="$HOME/Library/LaunchAgents"
settings="$HOME/.claude/settings.json"
core=local.claude-egress.core
menu=local.claude-egress.menu
pac=local.claude-egress.pac
pac_url=http://127.0.0.1:10000/pac
core_port=17896
core_host=127.0.0.1
core_listener=claude-only
core_group=claude-egress
core_socket=control.sock
domain="gui/$(id -u)"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"

build_tmp=""
rollback_dir=""
rollback_armed=0
pin_attempted=0
committed=0
restore_failed=0

core_touched=0
core_plist_existed=0
core_was_loaded=0
menu_touched=0
menu_plist_existed=0
menu_was_loaded=0
route_app_touched=0
route_app_existed=0
browser_app_touched=0
browser_app_existed=0

say() { printf '%s\n' "$*"; }
die() { printf 'STOP: %s\n' "$*" >&2; exit 1; }
ours() { [[ -d "$1" ]] && [[ "$(plutil -extract CFBundleIdentifier raw "$1/Contents/Info.plist" 2>/dev/null)" == "$2" ]]; }

# wait_for TRIES COMMAND...: retry every 0.5 s and return the last status of COMMAND.
wait_for() {
  local tries="$1" rc
  shift
  while true; do
    rc=0
    "$@" || rc=$?
    tries=$((tries - 1))
    [[ "$rc" -ne 0 && "$tries" -gt 0 ]] || return "$rc"
    sleep 0.5
  done
}

# Print "loaded", "absent" (launchctl print exit 113), or "unknown" (query error).
service_state() {
  local rc=0
  launchctl print "$domain/$1" >/dev/null 2>&1 || rc=$?
  case "$rc" in
    0) say loaded ;;
    113) say absent ;;
    *) say unknown ;;
  esac
}
loaded() { [[ "$(service_state "$1")" == loaded ]]; }
unloaded() { [[ "$(service_state "$1")" == absent ]]; }

# Print the PID launchd reports for a service, or nothing when it is not running.
service_pid() {
  launchctl print "$domain/$1" 2>/dev/null | awk '$1 == "pid" && $2 == "=" && $3 ~ /^[1-9]/ && !found { print $3; found = 1 }'
}
running() { [[ -n "$(service_pid "$1")" ]]; }

# The PID of the dedicated core is the only listener on port 17896, on 127.0.0.1 alone.
core_owns_port() {
  local pid listeners
  pid="$(service_pid "$core")" || return 1
  [[ -n "$pid" ]] || return 1
  listeners="$(lsof -nP -iTCP:"$core_port" -sTCP:LISTEN -F pn 2>/dev/null)" || return 1
  printf '%s\n' "$listeners" | awk -v want_pid="$pid" -v want_addr="${core_host}:${core_port}" '
    /^p/ { pid = substr($0, 2) }
    /^n/ { count++; if (pid != want_pid || substr($0, 2) != want_addr) bad = 1 }
    END { exit (count > 0 && !bad) ? 0 : 1 }
  '
}

# 127.0.0.1:17896 answers a SOCKS5 greeting (an HTTP controller would not).
port_speaks_socks5() {
  /usr/bin/python3 - "$core_host" "$core_port" <<'PY'
import socket, sys
try:
    with socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=2.0) as s:
        s.sendall(b"\x05\x01\x00")
        reply = s.recv(2)
        if len(reply) == 1:
            reply += s.recv(1)
except OSError:
    sys.exit(1)
sys.exit(0 if reply == b"\x05\x00" else 1)
PY
}

core_ready() { core_owns_port && port_speaks_socks5; }

# port_released PID: 0 = PID no longer listens on port 17896, 1 = it still does, 2 = unknown.
port_released() {
  local out rc=0
  out="$(lsof -nP -iTCP:"$core_port" -sTCP:LISTEN -F p 2>&1)" || rc=$?
  if [[ "$rc" -eq 0 ]]; then
    if grep -qx "p$1" <<<"$out"; then return 1; fi
    return 0
  fi
  # lsof exits 1 without output when nothing listens. On any other failure, accept only a refused connection.
  [[ "$rc" -eq 1 && -z "$out" ]] && return 0
  /usr/bin/python3 - "$core_host" "$core_port" <<'PY' || return 2
import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=1.0).close()
except ConnectionRefusedError:
    sys.exit(0)
except OSError:
    pass
sys.exit(1)
PY
}

# Refuse to replace or remove a LaunchAgent plist that this installer did not write.
check_plist_safe() {
  local expected=(mihomo -d "$dir" -f "$config")
  case "$1" in
    "$menu") expected=("$apps/Claude Route.app/Contents/MacOS/ClaudeRoute" --socket "$dir/$core_socket") ;;
    "$pac") expected=(/usr/bin/python3 "$dir/pac_server.py") ;;
  esac
  /usr/bin/python3 - "$agents/$1.plist" "$1" "${expected[@]}" <<'PY'
import os, plistlib, stat, sys

path, label, *expected = sys.argv[1:]

def refuse(reason):
    raise SystemExit(f"STOP: {path} {reason}; refusing to replace or remove it")

try:
    st = os.lstat(path)
except FileNotFoundError:
    raise SystemExit(0)
if stat.S_ISLNK(st.st_mode):
    refuse("is a symlink")
if not stat.S_ISREG(st.st_mode):
    refuse("is not a regular file")
if st.st_nlink > 1:
    refuse("has hard links")
try:
    with open(path, "rb") as fh:
        data = plistlib.load(fh)
except Exception as exc:
    refuse(f"cannot be parsed ({type(exc).__name__})")
if not isinstance(data, dict) or data.get("Label") != label:
    refuse(f"does not have the label {label}")
if "Program" in data:
    refuse("sets a Program key, which overrides ProgramArguments")
program = data.get("ProgramArguments")
if not isinstance(program, list) or not program or not all(isinstance(x, str) for x in program):
    refuse("has invalid ProgramArguments")
# mihomo may live in a different directory (Homebrew on Intel or Apple silicon).
if label.endswith(".core"):
    program = [os.path.basename(program[0]), *program[1:]]
if program != expected:
    refuse("runs a different command")
PY
}

# Validate that egress.yaml defines only claude-only on 127.0.0.1:17896 (udp: false),
# external-controller-unix strictly equal to control.sock, no other inbound/controller
# surfaces or enabled TUN, and a static select group starting with REJECT.
validate_config() {
  command -v ruby >/dev/null 2>&1 || die "ruby is required to validate $config"
  ruby -rdate -ryaml -e '
    cfg_path, listener_name, host, port_s, group_name, sock_name = ARGV
    port = Integer(port_s)
    cfg = YAML.safe_load(File.read(cfg_path, encoding: "UTF-8"), permitted_classes: [Date, Time, Symbol], aliases: true)
    abort("config must be a mapping") unless cfg.is_a?(Hash)

    %w[
      port socks-port mixed-port redir-port tproxy-port inbounds
      external-controller external-controller-tls external-controller-pipe external-controller-cors
      tunnels ss-config vmess-config tuic-server
    ].each do |key|
      abort("top-level key #{key} is not allowed in dedicated core config") unless cfg[key].nil?
    end

    abort("external-controller-unix must be set to #{sock_name}") unless cfg["external-controller-unix"] == sock_name

    tun = cfg["tun"]
    abort("tun must be disabled (enable: false) in dedicated core config") unless tun.nil? || (tun.is_a?(Hash) && tun["enable"] == false)

    dns = cfg["dns"] || {}
    abort("dns must be a mapping") unless dns.is_a?(Hash)
    abort("dns.listen is not allowed in dedicated core config") unless dns["listen"].to_s.strip.empty?

    listeners = cfg["listeners"]
    abort("listeners must be a list with exactly one entry (#{listener_name})") unless listeners.is_a?(Array) && listeners.length == 1
    l = listeners[0]
    abort("the single listener must be named #{listener_name}") unless l.is_a?(Hash) && l["name"] == listener_name
    abort("listener #{listener_name} must use type: mixed") unless l["type"] == "mixed"
    abort("listener #{listener_name} must listen on #{host}") unless l["listen"].to_s == host
    abort("listener #{listener_name} must use integer port #{port}") unless l["port"].is_a?(Integer) && l["port"] == port
    abort("listener #{listener_name} must set udp: false") unless l["udp"] == false
    abort("listener #{listener_name} must bind proxy: #{group_name}") unless l["proxy"] == group_name

    groups = cfg["proxy-groups"]
    abort("proxy-groups must be a list") unless groups.is_a?(Array)
    group_names = groups.select { |x| x.is_a?(Hash) && x["name"].is_a?(String) }.map { |x| x["name"] }
    matching = groups.select { |x| x.is_a?(Hash) && x["name"] == group_name }
    abort("missing or duplicate proxy-group #{group_name}") unless matching.length == 1
    g = matching[0]
    abort("proxy-group #{group_name} must be type: select") unless g["type"] == "select"
    dynamic_keys = %w[default-selected use include-all include-all-proxies include-all-providers filter exclude-filter exclude-type]
    check_static = ->(group) do
      dynamic_keys.each do |key|
        abort("proxy-group #{group["name"]} must not set #{key}") unless group[key].nil?
      end
    end
    check_static.call(g)

    members = g["proxies"]
    abort("proxy-group #{group_name} proxies must be a non-empty list") unless members.is_a?(Array) && !members.empty?
    abort("proxy-group #{group_name} must list REJECT first") unless members[0] == "REJECT"

    route_members = members.drop(1)
    dedicated_name = "\u{1F512} Anthropic"
    if group_names.include?(dedicated_name)
      matching = groups.select { |entry| entry.is_a?(Hash) && entry["name"] == dedicated_name }
      abort("selector must contain only REJECT and #{dedicated_name}") unless route_members == [dedicated_name]
      abort("duplicate proxy-group #{dedicated_name}") unless matching.length == 1
      fallback = matching[0]
      check_static.call(fallback)
      chain = fallback["proxies"]
      unless fallback["type"] == "fallback" && fallback["empty-fallback"] == "REJECT" &&
             chain.is_a?(Array) && chain.length == 3 && chain.last == "REJECT"
        abort("#{dedicated_name} must be a fallback with dedicated primary, backup, and REJECT")
      end
      route_members = chain.take(2)
    end

    proxies = cfg["proxies"] || []
    abort("proxies must be a list") unless proxies.is_a?(Array)
    proxy_map = {}
    proxies.each do |p|
      abort("each proxy entry must be a mapping with string name and type") unless p.is_a?(Hash) && p["name"].is_a?(String) && p["type"].is_a?(String)
      abort("duplicate proxy name #{p["name"]}") if proxy_map.key?(p["name"])
      abort("proxy name duplicates a proxy-group name") if group_names.include?(p["name"])
      proxy_map[p["name"]] = p
    end

    builtin = %w[DIRECT REJECT REJECT-DROP PASS COMPATIBLE GLOBAL]
    banned_types = %w[direct dns reject pass]
    seen = { "REJECT" => true }
    route_members.each do |m|
      abort("group member must be a string") unless m.is_a?(String)
      abort("duplicate group member #{m}") if seen.key?(m)
      seen[m] = true
      abort("built-in outbound #{m} is not allowed in #{group_name}") if builtin.include?(m.upcase)
      abort("nested proxy-group #{m} is not allowed in #{group_name}") if group_names.include?(m)
      abort("member #{m} in #{group_name} must be defined under proxies") unless proxy_map.key?(m)
      p = proxy_map[m]
      t = p["type"].downcase
      abort("member #{m} has disallowed outbound type #{t}") if banned_types.include?(t)
      if group_names.include?(dedicated_name) && !p["dialer-proxy"].nil?
        abort("member #{m} must be a static dedicated outbound without a dialer-proxy")
      end
    end
  ' "$config" "$core_listener" "$core_host" "$core_port" "$core_group" "$core_socket"
}

# The physical interface. The default route points at utun while FlClash TUN is on.
interface() {
  local name
  for name in $(ifconfig -l); do
    [[ $name == en* ]] && ipconfig getifaddr "$name" >/dev/null 2>&1 && { say "$name"; return; }
  done
  return 1
}

check() {
  local ok=0 name
  row() { printf '%-9s %s\n' "$1" "$2"; }
  [[ "$(uname)" == Darwin ]] || die "macOS only"
  if command -v mihomo >/dev/null; then row ok "mihomo"; else row missing "mihomo: brew install mihomo"; ok=1; fi
  if xcrun -f swiftc >/dev/null 2>&1; then row ok "Swift compiler"; else row missing "Swift compiler: xcode-select --install"; ok=1; fi
  if [[ -d "/Applications/FlClash.app" ]]; then row ok "FlClash"; else row missing "FlClash: https://github.com/chen08209/FlClash/releases"; fi
  if [[ -d "/Applications/Google Chrome.app" ]]; then row ok "Google Chrome"; else row skipped "Google Chrome not found, the separate browser will not be installed"; fi
  if name="$(interface)"; then row ok "network interface $name"; else row missing "no active en* interface"; ok=1; fi
  if core_owns_port; then row ok "dedicated core owns ${core_host}:${core_port}"
  elif nc -z "$core_host" "$core_port" 2>/dev/null; then row conflict "another program already listens on ${core_host}:${core_port}"; ok=1
  elif loaded "$core"; then row stopped "dedicated core is loaded but not listening; install restarts it, and $dir/core.log says why"
  else row ok "port ${core_port} is free"; fi
  if [[ ! -f "$config" ]]; then row todo "nodes: install creates $config for you to fill in"
  elif grep -q '<YOUR_NODE' "$config"; then row todo "nodes: replace the <YOUR_...> placeholders in $config"
  else row ok "nodes are filled in"; fi
  return $ok
}

# write_plist LABEL KEEPALIVE LOG PROGRAM ARGS...
write_plist() {
  /usr/bin/python3 - "$@" <<'PY'
import plistlib, sys
label, keep, log, *program = sys.argv[1:]
sys.stdout.buffer.write(plistlib.dumps({
    "Label": label, "ProgramArguments": program, "RunAtLoad": True, "KeepAlive": keep == "yes",
    "StandardOutPath": log, "StandardErrorPath": log}))
PY
}

# plist LABEL KEEPALIVE LOG PROGRAM ARGS...: staged in the same directory, then renamed into place.
plist() {
  local staged
  staged="$(mktemp "$agents/.$1.plist.XXXXXX")"
  if ! write_plist "$@" > "$staged" || ! mv -f "$staged" "$agents/$1.plist"; then
    rm -f "$staged"
    die "could not write $agents/$1.plist"
  fi
}

# Unload a service and wait until launchd no longer knows it. bootout may report an error
# such as "Operation now in progress" while the service is still shutting down, so only the
# final state counts.
stop() {
  launchctl bootout "$domain/$1" 2>/dev/null || true
  wait_for 20 unloaded "$1"
}

start() {
  stop "$1" || die "service $1 did not unload in time"
  launchctl bootstrap "$domain" "$agents/$1.plist"
}

# bundle PATH IDENTIFIER EXECUTABLE HIDDEN: creates the bundle skeleton
bundle() {
  mkdir -p "$1/Contents/MacOS"
  /usr/bin/python3 - "$2" "$3" "$4" <<'PY' > "$1/Contents/Info.plist"
import plistlib, sys
identifier, executable, hidden = sys.argv[1:]
sys.stdout.buffer.write(plistlib.dumps({
    "CFBundleIdentifier": identifier, "CFBundleExecutable": executable, "CFBundlePackageType": "APPL",
    "LSMinimumSystemVersion": "14.0", "LSUIElement": hidden == "yes"}))
PY
}

place() { rm -rf "${apps:?}/$2"; mv "$1/$2" "$apps/$2"; }

# Report whether the 6 template proxy keys are in settings.json, without writing:
#   pinned   - all 6 match
#   unpinned - the file does not exist, or at least one key is missing or different
#   unknown  - dangling symlink, unreadable file, invalid JSON, or an unexpected shape
settings_commit_state() {
  /usr/bin/python3 - "$settings" "$src/../templates/claude-settings.env.json" <<'PY'
import json, os, sys
from pathlib import Path

try:
    template = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))["env"]
    try:
        os.lstat(sys.argv[1])
    except FileNotFoundError:
        print("unpinned")
        raise SystemExit(0)
    env = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")).get("env", {})
    print("pinned" if all(env.get(k) == v for k, v in template.items()) else "unpinned")
except Exception:
    print("unknown")
PY
}

# pin_cli check|apply: merge the 6 proxy keys into settings.json. os.replace is the commit point.
# The backup is deleted only when os.replace was never attempted.
pin_cli() {
  /usr/bin/python3 - "$1" "$settings" "$src/../templates/claude-settings.env.json" <<'PY'
import json, os, signal, sys, tempfile, time
from pathlib import Path

mode, raw_path = sys.argv[1], Path(sys.argv[2])
template = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))["env"]
path = raw_path.resolve()

original, current, file_mode = None, {}, 0o600
if path.exists():
    original = path.read_bytes()
    current = json.loads(original.decode("utf-8"))
    file_mode = path.stat().st_mode & 0o777
if not isinstance(current, dict) or not isinstance(current.get("env", {}), dict):
    raise SystemExit(f"STOP: {path} and its 'env' field must be JSON objects")
if mode == "check":
    raise SystemExit(0)

env = current.get("env", {})
if all(env.get(k) == v for k, v in template.items()):
    print("Claude Code is already pinned to 127.0.0.1:17896")
    raise SystemExit(0)

def write_synced(fd, data):
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())

def check_unchanged():
    now = path.read_bytes() if path.exists() else None
    if raw_path.resolve() != path or now != original:
        raise SystemExit("STOP: settings file changed during install; leaving the current file untouched")

path.parent.mkdir(parents=True, exist_ok=True)
fd, draft_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
draft = Path(draft_name)
backup = None
replace_attempted = False
try:
    os.fchmod(fd, file_mode)
    current["env"] = {**env, **template}
    write_synced(fd, (json.dumps(current, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    if original is not None:
        stem = f"{path.name}.claude-egress-{time.strftime('%Y%m%d-%H%M%S')}"
        counter = 0
        while backup is None:
            candidate = path.with_name(stem + (f"-{counter}" if counter else "") + ".bak")
            try:
                backup_fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, file_mode)
            except FileExistsError:
                counter += 1
                continue
            backup = candidate
            write_synced(backup_fd, original)
    # A signal must not separate the final check from the replacement.
    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, signal.SIG_IGN)
    check_unchanged()
    replace_attempted = True
    os.replace(draft, path)
except BaseException:
    draft.unlink(missing_ok=True)
    if backup is not None and not replace_attempted:
        backup.unlink(missing_ok=True)
    raise

if backup is not None:
    print(f"Backed up settings to {backup}")
print("Pinned Claude Code to 127.0.0.1:17896")
PY
}

# Report one failed rollback step. The snapshots are kept when any step fails.
rollback_failed() {
  printf 'ERROR: %s\n' "$*" >&2
  restore_failed=1
  return 1
}

restore_plist() {
  local dst="$agents/$1.plist" snap="$rollback_dir/$1.plist" existed="$2" staged=""
  if [[ -L "$dst" ]]; then
    rollback_failed "$dst is now a symlink; leaving it alone"
  elif [[ "$existed" -eq 0 ]]; then
    rm -f "$dst" || rollback_failed "could not remove the new plist $dst"
  elif ! { staged="$(mktemp "$agents/.$1.plist.XXXXXX")" && cp -p "$snap" "$staged" && mv -f "$staged" "$dst"; }; then
    rm -f "$staged"
    rollback_failed "could not restore $dst from $snap"
  fi
}

restore_app() {
  local dst="$apps/$1" snap="$rollback_dir/$1" existed="$2" staged=""
  if [[ "$existed" -eq 0 ]]; then
    rm -rf "${dst:?}" || rollback_failed "could not remove the new app $dst"
  elif ! { staged="$(mktemp -d "$apps/.restore.XXXXXX")" && cp -Rp "$snap" "$staged/app" && rm -rf "${dst:?}" && mv "$staged/app" "$dst"; }; then
    rm -rf "$staged"
    rollback_failed "could not restore $dst from $snap"
  else
    rm -rf "$staged"
  fi
}

restart_old_service() {
  launchctl bootstrap "$domain" "$agents/$1.plist" 2>/dev/null \
    || rollback_failed "could not restart the previous service $1" || return 1
  if [[ "$1" == "$core" ]]; then wait_for 20 core_ready; else wait_for 20 running "$1"; fi \
    || rollback_failed "previous service $1 did not become ready after restore"
}

cleanup_on_exit() {
  local rc="$1" sig="${2:-}" core_ok=1 menu_ok=1
  trap - EXIT
  trap '' HUP INT TERM
  set +e

  # The settings file itself tells whether an interrupted pin_cli took effect.
  if [[ "$pin_attempted" -eq 1 && "$committed" -eq 0 ]]; then
    case "$(settings_commit_state 2>/dev/null)" in
      pinned)
        printf 'WARNING: Claude Code settings already contain all 6 proxy keys; keeping the new services.\n' >&2
        committed=1
        ;;
      unpinned) ;;
      *)
        printf 'WARNING: cannot read the Claude Code settings; keeping the new services and the snapshots.\n' >&2
        committed=1
        restore_failed=1
        ;;
    esac
  fi

  if [[ "$rollback_armed" -eq 1 && "$committed" -eq 0 ]]; then
    printf 'STOP: install %s (exit %s); restoring previous services and apps.\n' "${sig:+interrupted by SIG}${sig:-failed}" "$rc" >&2
    # Stop the new services, restore the files, then restart an old service only if all it needs is back.
    if [[ "$menu_touched" -eq 1 ]]; then stop "$menu" || { menu_ok=0; rollback_failed "$menu did not unload"; }; fi
    if [[ "$core_touched" -eq 1 ]]; then stop "$core" || { core_ok=0; rollback_failed "$core did not unload"; }; fi
    if [[ "$browser_app_touched" -eq 1 ]]; then restore_app "Claude Browser.app" "$browser_app_existed"; fi
    if [[ "$route_app_touched" -eq 1 ]]; then restore_app "Claude Route.app" "$route_app_existed" || menu_ok=0; fi
    if [[ "$core_touched" -eq 1 ]]; then restore_plist "$core" "$core_plist_existed" || core_ok=0; fi
    if [[ "$menu_touched" -eq 1 ]]; then restore_plist "$menu" "$menu_plist_existed" || menu_ok=0; fi
    if [[ "$core_touched" -eq 1 && "$core_was_loaded" -eq 1 ]]; then
      if [[ "$core_ok" -eq 1 ]]; then restart_old_service "$core" || core_ok=0
      else rollback_failed "skipping restart of previous $core because an earlier step failed"; fi
    fi
    if [[ "$menu_touched" -eq 1 && "$menu_was_loaded" -eq 1 ]]; then
      if [[ "$core_ok" -eq 1 && "$menu_ok" -eq 1 ]]; then restart_old_service "$menu"
      else rollback_failed "skipping restart of previous $menu because an earlier step failed"; fi
    fi
  fi

  [[ -z "$build_tmp" ]] || rm -rf "$build_tmp"
  if [[ -n "$rollback_dir" && "$restore_failed" -eq 0 ]]; then
    rm -rf "$rollback_dir"
  elif [[ -n "$rollback_dir" ]]; then
    printf 'WARNING: snapshots preserved at %s; if anything is missing from %s or %s, copy it back by hand.\n' "$rollback_dir" "$apps" "$agents" >&2
  fi
  return "$rc"
}

handle_signal() {
  cleanup_on_exit "$2" "$1" || true
  exit "$2"
}

core_route() { "$apps/Claude Route.app/Contents/MacOS/ClaudeRoute" --socket "$dir/$core_socket" --status; }

install() {
  local name bin fresh=0
  check || die "fix the items above, then run install again"
  for name in "$core" "$menu"; do
    check_plist_safe "$name"
    case "$(service_state "$name")" in
      unknown) die "failed to query service $name; refusing to continue" ;;
      loaded) [[ -f "$agents/$name.plist" ]] || die "service $name is loaded but its plist is missing, so a failed install could not be undone; run '$0 uninstall' first" ;;
    esac
  done
  umask 077
  mkdir -p "$dir"
  if [[ ! -f "$config" ]]; then
    name="$(interface)"
    sed -e "s/^interface-name: en0/interface-name: $name/" -e "s/#en0/#$name/" "$src/egress.example.yaml" > "$config"
  fi
  if grep -q '<YOUR_NODE' "$config"; then
    say "NEXT: put your nodes in $config, then run install again. Nothing else was changed."
    exit 4
  fi
  # The core stores the selected route in cache.db. Without it, the core must start on REJECT.
  [[ -e "$dir/cache.db" ]] || fresh=1
  bin="$(command -v mihomo)"
  "$bin" -t -d "$dir" -f "$config" >/dev/null || die "mihomo rejected $config. Check it with: mihomo -t -d '$dir' -f '$config'"
  validate_config || die "$config does not fit the dedicated core; fix the line above, using $src/egress.example.yaml as the reference"
  if [[ -L "$dir/$core_socket" || ( -e "$dir/$core_socket" && ! -S "$dir/$core_socket" ) ]]; then
    die "$dir/$core_socket is a symlink or not a Unix socket; mihomo would delete it, so move it away first"
  fi
  for name in "Claude Route.app local.claude-route" "Claude Browser.app local.claude-browser"; do
    if [[ -e "$apps/${name% *}" ]] && ! ours "$apps/${name% *}" "${name##* }"; then
      die "$apps/${name% *} belongs to something else"
    fi
  done
  pin_cli check || die "invalid JSON in $settings; fix it before installing"

  mkdir -p "$agents" "$apps"
  # The build directory is always removed. The snapshots stay when a rollback step fails.
  trap 'handle_signal HUP 129' HUP
  trap 'handle_signal INT 130' INT
  trap 'handle_signal TERM 143' TERM
  trap 'cleanup_on_exit $?' EXIT
  build_tmp="$(mktemp -d)"
  rollback_dir="$(mktemp -d "$dir/.rollback.XXXXXX")"

  bundle "$build_tmp/Claude Route.app" local.claude-route ClaudeRoute yes
  xcrun swiftc -target "$(uname -m)-apple-macosx14.0" -O "$src/ClaudeRoute.swift" \
    -o "$build_tmp/Claude Route.app/Contents/MacOS/ClaudeRoute"
  codesign --force --sign - "$build_tmp/Claude Route.app" 2>/dev/null
  if [[ -d "/Applications/Google Chrome.app" ]]; then
    bundle "$build_tmp/Claude Browser.app" local.claude-browser ClaudeBrowser no
    cp "$src/claude_browser.py" "$build_tmp/Claude Browser.app/Contents/MacOS/ClaudeBrowser"
    chmod 755 "$build_tmp/Claude Browser.app/Contents/MacOS/ClaudeBrowser"
  fi

  if loaded "$core"; then core_was_loaded=1; fi
  if loaded "$menu"; then menu_was_loaded=1; fi
  if [[ -f "$agents/$core.plist" ]]; then cp -p "$agents/$core.plist" "$rollback_dir/"; core_plist_existed=1; fi
  if [[ -f "$agents/$menu.plist" ]]; then cp -p "$agents/$menu.plist" "$rollback_dir/"; menu_plist_existed=1; fi
  if [[ -d "$apps/Claude Route.app" ]]; then cp -Rp "$apps/Claude Route.app" "$rollback_dir/"; route_app_existed=1; fi
  if [[ -d "$apps/Claude Browser.app" ]]; then cp -Rp "$apps/Claude Browser.app" "$rollback_dir/"; browser_app_existed=1; fi

  rollback_armed=1
  core_touched=1
  plist "$core" yes "$dir/core.log" "$bin" -d "$dir" -f "$config"
  start "$core"
  wait_for 20 core_ready || die "the dedicated core does not uniquely own ${core_host}:${core_port} or does not answer SOCKS5; see $dir/core.log"
  say "Dedicated core is running and owns ${core_host}:${core_port}"

  route_app_touched=1
  place "$build_tmp" "Claude Route.app"
  menu_touched=1
  plist "$menu" no /dev/null "$apps/Claude Route.app/Contents/MacOS/ClaudeRoute" --socket "$dir/$core_socket"
  start "$menu"
  say "Menu bar selector installed"
  if [[ -d "$build_tmp/Claude Browser.app" ]]; then
    browser_app_touched=1
    place "$build_tmp" "Claude Browser.app"
    say "Separate browser installed: $apps/Claude Browser.app"
  fi

  # Everything below must still hold at the moment Claude Code is pinned.
  name="$(wait_for 10 core_route)" || die "the core's control socket does not answer; see $dir/core.log"
  [[ "$fresh" -eq 0 || "$name" == REJECT ]] || die "a new core must start on REJECT, not on '$name'"
  core_ready || die "the dedicated core lost ${core_host}:${core_port} before Claude Code was pinned; see $dir/core.log"
  say "Current route: $name"
  pin_attempted=1
  pin_cli apply
  committed=1

  cat <<NEXT

Three steps are left for you:
1. Click the shield in the menu bar and pick a route. REJECT means blocked, and a first install always starts there.
2. Choose how Claude Desktop reaches the core:
   TUN: in FlClash, add this override script, attach it to every profile, and use rule mode with TUN on:
     $src/flclash-relay.js
   PAC and LuLu: run  bash "$src/setup.sh" pac-install
3. Turn on the pf firewall. It is required with TUN and optional with PAC and LuLu:
   sudo sh "$src/killswitch.sh" install
Then restart Claude Code.
NEXT
}

# Check both the effective settings and saved settings on every network service.
pac_usage() {
  LC_ALL=C /usr/bin/python3 - <<'PY'
import re, shutil, subprocess

LOCAL_PAC = re.compile(r"http://(?:127\.0\.0\.1|localhost):10000/(?:pac|claude\.pac)(?:[?#].*)?", re.I)
SERVICE_HEADER = "An asterisk (*) denotes that a network service is disabled."

def query(*args):
    try:
        return subprocess.check_output(args, stderr=subprocess.DEVNULL, text=True, timeout=6)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""

def effective_state():
    lines = query("scutil", "--proxy").strip().splitlines()
    if len(lines) < 2 or lines[0].strip() != "<dictionary> {" or lines[-1].strip() != "}":
        return "unknown"
    unknown = False
    # Scoped (including inactive) PAC settings must not be hidden by top-level values.
    scopes = [{}]
    for line in lines[1:-1]:
        line = line.strip()
        if line == "}" and len(scopes) > 1:
            settings = scopes.pop()
            unknown |= settings.get("ProxyAutoConfigEnable") == "1" and not settings.get("ProxyAutoConfigURLString")
            continue
        match = re.fullmatch(r"([^:]+) :\s*(.*)", line)
        if not match:
            unknown = True
            continue
        key, value = (x.strip() for x in match.groups())
        if key == "ProxyAutoConfigURLString" and LOCAL_PAC.fullmatch(value):
            return "in_use"
        if key in ("ProxyAutoConfigURLString", "ProxyAutoConfigEnable"):
            unknown |= key in scopes[-1] or (key == "ProxyAutoConfigEnable" and value not in ("0", "1"))
            scopes[-1][key] = value
        if value in ("<dictionary> {", "<array> {"):
            scopes.append({})
    if unknown or len(scopes) != 1 or (scopes[0].get("ProxyAutoConfigEnable") == "1" and not scopes[0].get("ProxyAutoConfigURLString")):
        return "unknown"
    return "unused"

def saved_state():
    networksetup = shutil.which("networksetup")
    if not networksetup:
        return "unknown"
    lines = query(networksetup, "-listallnetworkservices").strip().splitlines()
    if not lines or lines[0].strip() != SERVICE_HEADER:
        return "unknown"
    unknown = False
    for line in lines[1:]:
        name = line.strip()
        if name.startswith("*"):
            name = name[1:].lstrip()
        if not name:
            continue
        settings = query(networksetup, "-getautoproxyurl", name)
        enabled = re.findall(r"^Enabled:[ \t]*(Yes|No)[ \t]*$", settings, re.M)
        urls = re.findall(r"^URL:[ \t]*([^\n]*)$", settings, re.M)
        if enabled == ["Yes"] and len(urls) == 1 and LOCAL_PAC.fullmatch(urls[0].strip()):
            return "in_use"
        if len(enabled) != 1 or len(urls) != 1 or (enabled == ["Yes"] and urls[0].strip() in ("", "(null)")):
            unknown = True
    return "unknown" if unknown else "unused"

states = (effective_state(), saved_state())
print("in_use" if "in_use" in states else "unknown" if "unknown" in states else "unused")
PY
}

require_pac_unused() {
  case "$(pac_usage)" in
    unused) ;;
    in_use) die "macOS still uses the local PAC. Quit the Claude apps and change the automatic proxy setting on every configured network service first" ;;
    *) die "could not verify macOS automatic proxy settings; keeping the PAC and core installed" ;;
  esac
}

pac_ready() { curl -q -sf --noproxy '*' --max-time 2 "$pac_url" 2>/dev/null | cmp -s - "$dir/claude.pac"; }

pac_replace() {
  # Replace the destination itself. mv can follow a symlink to a directory.
  /usr/bin/python3 -c 'import os, sys; os.replace(sys.argv[1], sys.argv[2])' "$1" "$2"
}

finish_pac_operation() {
  local rc="$1"
  trap - EXIT
  trap '' HUP INT TERM
  if [[ "$#" -eq 2 ]]; then "$2" "$rc" || rc=1; fi
  rmdir "$dir/.pac.lock" || rc=1
  exit "$rc"
}

acquire_pac_lock() {
  local path interrupted=0
  for path in "$HOME/.config" "$dir"; do
    [[ ! -L "$path" && ( ! -e "$path" || -d "$path" ) ]] || die "$path is a symlink or not a directory"
  done
  umask 077
  mkdir -p "$dir"
  # Defer signals until the lock attempt has completed and cleanup is registered.
  trap 'interrupted=1' HUP INT TERM
  if ! (trap '' HUP INT TERM; mkdir "$dir/.pac.lock" 2>/dev/null); then
    if [[ -e "$dir/.pac.lock" || -L "$dir/.pac.lock" ]]; then
      die "another PAC setup operation is already in progress"
    fi
    die "could not acquire the PAC setup lock in $dir"
  fi
  trap "finish_pac_operation \$? ${1-}" EXIT
  trap 'exit 1' HUP INT TERM
  if [[ "$interrupted" -eq 1 ]]; then exit 1; fi
}

# Run in a subshell so PAC rollback traps are scoped to this transaction.
pac_install() (
  local i path state_stage="" agent_stage="" was_loaded=0 stopping=0 swapping=0 bootstrapping=0
  local port="${1-7890}"
  local targets=("$dir/pac_server.py" "$dir/claude.pac" "$agents/$pac.plist")
  local backups=() staged=()
  [[ "$#" -le 1 ]] || die "usage: $0 pac-install [FLCLASH_PORT]"
  [[ "$port" =~ ^[1-9][0-9]{0,4}$ && "$port" -le 65535 && "$port" -ne "$core_port" && "$port" -ne 10000 ]] \
    || die "FlClash's mixed port must be a decimal integer in 1..65535, excluding $core_port and 10000"
  finish_pac_install() {
    local rc="$1" restore_ok=1 i
    if [[ "$rc" -ne 0 && "$stopping" -eq 1 ]]; then
      if [[ "$bootstrapping" -eq 1 ]]; then
        stop "$pac" || restore_ok=0
      fi
      if [[ "$swapping" -eq 1 ]]; then
        for i in 0 1 2; do
          if [[ -L "${targets[i]}" || ( -e "${targets[i]}" && ! -f "${targets[i]}" ) ]]; then
            restore_ok=0
          elif [[ -f "${backups[i]}" ]]; then
            pac_replace "${backups[i]}" "${targets[i]}" || restore_ok=0
          else
            rm -f "${targets[i]}" || restore_ok=0
          fi
        done
      fi
      if [[ "$restore_ok" -eq 1 && "$was_loaded" -eq 1 ]]; then
        case "$(service_state "$pac")" in
          absent) launchctl bootstrap "$domain" "$agents/$pac.plist" || restore_ok=0 ;;
          unknown) restore_ok=0 ;;
        esac
        loaded "$pac" && wait_for 20 pac_ready || restore_ok=0
      fi
      if [[ "$restore_ok" -eq 0 ]]; then
        printf 'STOP: PAC rollback incomplete; remaining snapshots preserved in %s and %s\n' "$state_stage" "$agent_stage" >&2
        return 1
      fi
      printf 'PAC rollback restored the previous files and service state.\n' >&2
    elif [[ "$rc" -ne 0 ]]; then
      printf 'PAC installation stopped before replacing any files or services.\n' >&2
    fi
    if [[ -n "$state_stage" ]]; then rm -rf "$state_stage" || rc=1; fi
    if [[ -n "$agent_stage" ]]; then rm -rf "$agent_stage" || rc=1; fi
    return "$rc"
  }

  acquire_pac_lock finish_pac_install
  for path in "$HOME/Library" "$agents"; do
    [[ ! -L "$path" && ( ! -e "$path" || -d "$path" ) ]] || die "$path is a symlink or not a directory"
  done
  for path in "${targets[@]}" "$dir/pac.log"; do
    [[ ! -L "$path" && ( ! -e "$path" || -f "$path" ) ]] || die "$path is a symlink or not a regular file"
  done
  core_ready || die "the dedicated core is not running; run '$0 install' first"
  check_plist_safe "$pac"
  case "$(service_state "$pac")" in
    unknown) die "failed to query service $pac; keeping installed files" ;;
    loaded)
      [[ -f "$agents/$pac.plist" ]] || die "$pac is loaded but its plist is missing; cannot restore the previous service"
      was_loaded=1 ;;
  esac

  mkdir -p "$agents"
  state_stage="$(mktemp -d "$dir/.pac-install.XXXXXX")"
  agent_stage="$(mktemp -d "$agents/.pac-install.XXXXXX")"
  backups=("$state_stage/old-server" "$state_stage/old-pac" "$agent_stage/old-plist")
  staged=("$state_stage/pac_server.py" "$state_stage/claude.pac" "$agent_stage/$pac.plist")
  cp "$src/pac_server.py" "${staged[0]}"
  sed "s/%mixed-port%/$port/" "$src/../templates/clash-party.pac" > "${staged[1]}"
  write_plist "$pac" yes "$dir/pac.log" /usr/bin/python3 "$dir/pac_server.py" > "${staged[2]}"
  for i in 0 1 2; do
    if [[ -f "${targets[i]}" ]]; then cp -p "${targets[i]}" "${backups[i]}"; fi
  done

  stopping=1
  if [[ "$was_loaded" -eq 1 ]]; then stop "$pac" || die "$pac did not unload in time"; fi
  if nc -z 127.0.0.1 10000 2>/dev/null; then die "another program already listens on 127.0.0.1:10000"; fi
  swapping=1
  for i in 0 1 2; do pac_replace "${staged[i]}" "${targets[i]}"; done
  bootstrapping=1
  launchctl bootstrap "$domain" "$agents/$pac.plist" || die "could not bootstrap $pac"
  wait_for 20 pac_ready || die "$pac_url does not answer; see $dir/pac.log"
  cat <<NEXT
The PAC file is served at $pac_url. Other public hosts use FlClash's mixed port $port with DIRECT fallback.
Left for you, in this order:
1. Add the LuLu rules from $src/../templates/lulu-rules.template.json.
2. Turn off System Proxy in FlClash. It would replace the PAC setting.
3. Note your current setting, then switch each network service you use:
   networksetup -getautoproxyurl Wi-Fi
   networksetup -setautoproxyurl Wi-Fi $pac_url
4. Restart Claude Desktop.
NEXT
  exit 0
)

pac_remove() (
  acquire_pac_lock
  # Without its PAC file, macOS connects directly.
  require_pac_unused
  check_plist_safe "$pac"
  stop "$pac" || die "$pac did not unload in time; keeping installed files"
  rm -f "$agents/$pac.plist" "$dir/pac_server.py" "$dir/claude.pac" "$dir/pac.log"
  say "Removed the PAC service"
)

uninstall() (
  local label name old_pid rc=0
  acquire_pac_lock
  require_pac_unused
  [[ ! -e "$agents/$pac.plist" && ! -L "$agents/$pac.plist" ]] || die "the PAC service is still installed; run '$0 pac-remove' first"
  for label in "$menu" "$core"; do
    check_plist_safe "$label"
    [[ "$(service_state "$label")" != unknown ]] || die "failed to query $label; keeping installed files"
  done
  old_pid="$(service_pid "$core" || true)"
  for label in "$menu" "$core"; do
    if ! unloaded "$label"; then
      stop "$label" || die "$label did not unload in time; keeping installed files"
    fi
  done
  # Without a PID the core was not running, so whatever listens on the port now is not ours.
  if [[ -n "$old_pid" ]]; then
    wait_for 10 port_released "$old_pid" || rc=$?
    case "$rc" in
      0) ;;
      1) die "${core_host}:${core_port} is still held after stopping $core (pid $old_pid); keeping installed files" ;;
      *) die "could not confirm that ${core_host}:${core_port} is free after stopping $core; keeping installed files" ;;
    esac
  fi
  rm -f "$agents/$menu.plist" "$agents/$core.plist"
  for name in "Claude Route.app local.claude-route" "Claude Browser.app local.claude-browser"; do
    if ours "$apps/${name% *}" "${name##* }"; then rm -rf "${apps:?}/${name% *}"; fi
  done
  cat <<NEXT
Removed the core service and both apps.
Kept: $dir (your nodes and the last selected route) and the browser profile.
Claude Code stays pinned to port 17896. To undo that, remove the 6 proxy keys from $settings, or compare it with the .bak file created during install.
Still to do by hand: detach the FlClash script, and run
   sudo sh "$src/killswitch.sh" remove
NEXT
)

case "${1:-}" in
  check | install | uninstall) "$1" ;;
  pac-install) shift; pac_install "$@" ;;
  pac-remove) pac_remove ;;
  *) say "Usage: $0 check|install|uninstall|pac-install [FLCLASH_PORT]|pac-remove" >&2; exit 2 ;;
esac
