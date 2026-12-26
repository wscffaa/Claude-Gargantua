#!/bin/bash
# FlClash route: dedicated core, menu bar selector, separate browser, CLI proxy pinning.
# Usage: setup.sh check|install|uninstall   (never needs sudo)
set -euo pipefail

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dir="$HOME/.config/claude-egress"
config="$dir/egress.yaml"
apps="$HOME/Applications"
agents="$HOME/Library/LaunchAgents"
settings="$HOME/.claude/settings.json"
core=local.claude-egress.core
menu=local.claude-egress.menu
domain="gui/$(id -u)"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"

say() { printf '%s\n' "$*"; }
die() { printf 'STOP: %s\n' "$*" >&2; exit 1; }
ours() { [[ "$(plutil -extract CFBundleIdentifier raw "$1/Contents/Info.plist" 2>/dev/null)" == "$2" ]]; }
loaded() { launchctl print "$domain/$1" >/dev/null 2>&1; }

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
  if loaded "$core"; then row ok "dedicated core is installed"
  elif nc -z 127.0.0.1 17896 2>/dev/null; then row conflict "another program already listens on 127.0.0.1:17896"; ok=1
  else row ok "port 17896 is free"; fi
  if [[ ! -f "$config" ]]; then row todo "nodes: install creates $config for you to fill in"
  elif grep -q '<YOUR_NODE' "$config"; then row todo "nodes: replace the <YOUR_...> placeholders in $config"
  else row ok "nodes are filled in"; fi
  return $ok
}

# plist LABEL KEEPALIVE LOG PROGRAM ARGS...
plist() {
  /usr/bin/python3 - "$@" <<'PY' > "$agents/$1.plist"
import plistlib, sys
label, keep, log, *program = sys.argv[1:]
sys.stdout.buffer.write(plistlib.dumps({
    "Label": label, "ProgramArguments": program, "RunAtLoad": True, "KeepAlive": keep == "yes",
    "StandardOutPath": log, "StandardErrorPath": log}))
PY
}

start() {
  launchctl bootout "$domain/$1" 2>/dev/null || true
  local _
  for _ in 1 2 3 4 5 6 7 8 9 10; do loaded "$1" || break; sleep 0.5; done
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

pin_cli() {
  /usr/bin/python3 - "$settings" "$src/../templates/claude-settings.env.json" <<'PY'
import json, os, shutil, sys, time
from pathlib import Path
path, template = Path(sys.argv[1]).resolve(), json.loads(Path(sys.argv[2]).read_text())["env"]
current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
env = current.get("env", {})
if all(env.get(k) == v for k, v in template.items()):
    print("Claude Code is already pinned to 127.0.0.1:17896")
    raise SystemExit
path.parent.mkdir(parents=True, exist_ok=True)
if path.exists():
    backup = path.with_name(f"{path.name}.claude-egress-{time.strftime('%Y%m%d-%H%M%S')}.bak")
    shutil.copy2(path, backup)
    print(f"Backed up settings to {backup}")
current["env"] = {**env, **template}
draft = path.with_name(path.name + ".tmp")
draft.touch(mode=0o600)
draft.write_text(json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
if path.exists():
    shutil.copymode(path, draft)
os.replace(draft, path)
print("Pinned Claude Code to 127.0.0.1:17896")
PY
}

install() {
  local name bin tmp _
  check || die "fix the items above, then run install again"
  umask 077
  mkdir -p "$dir" "$agents" "$apps"
  if [[ ! -f "$config" ]]; then
    name="$(interface)"
    sed -e "s/^interface-name: en0/interface-name: $name/" -e "s/#en0/#$name/" "$src/egress.example.yaml" > "$config"
  fi
  if grep -q '<YOUR_NODE' "$config"; then
    say "NEXT: put your nodes in $config, then run install again. Nothing else was changed."
    exit 4
  fi
  bin="$(command -v mihomo)"
  "$bin" -t -d "$dir" -f "$config" >/dev/null || die "mihomo rejected $config. Check it with: mihomo -t -d '$dir' -f '$config'"
  for name in "Claude Route.app local.claude-route" "Claude Browser.app local.claude-browser"; do
    if [[ -e "$apps/${name% *}" ]] && ! ours "$apps/${name% *}" "${name##* }"; then
      die "$apps/${name% *} belongs to something else"
    fi
  done

  # Build everything before changing what is running.
  tmp="$(mktemp -d)"
  # shellcheck disable=SC2064
  trap "rm -rf '$tmp'" EXIT
  bundle "$tmp/Claude Route.app" local.claude-route ClaudeRoute yes
  xcrun swiftc -target "$(uname -m)-apple-macosx14.0" -O "$src/ClaudeRoute.swift" \
    -o "$tmp/Claude Route.app/Contents/MacOS/ClaudeRoute"
  codesign --force --sign - "$tmp/Claude Route.app" 2>/dev/null

  plist "$core" yes "$dir/core.log" "$bin" -d "$dir" -f "$config"
  start "$core"
  for _ in $(seq 20); do
    "$tmp/Claude Route.app/Contents/MacOS/ClaudeRoute" --socket "$dir/control.sock" --status >/dev/null 2>&1 && break
    sleep 0.5
  done
  name="$("$tmp/Claude Route.app/Contents/MacOS/ClaudeRoute" --socket "$dir/control.sock" --status)" || die "the core did not start, see $dir/core.log"
  say "Dedicated core is running. Current route: $name"

  place "$tmp" "Claude Route.app"
  plist "$menu" no /dev/null "$apps/Claude Route.app/Contents/MacOS/ClaudeRoute" --socket "$dir/control.sock"
  start "$menu"
  say "Menu bar selector installed"
  if [[ -d "/Applications/Google Chrome.app" ]]; then
    bundle "$tmp/Claude Browser.app" local.claude-browser ClaudeBrowser no
    cp "$src/claude_browser.py" "$tmp/Claude Browser.app/Contents/MacOS/ClaudeBrowser"
    chmod 755 "$tmp/Claude Browser.app/Contents/MacOS/ClaudeBrowser"
    place "$tmp" "Claude Browser.app"
    say "Separate browser installed: $apps/Claude Browser.app"
  fi
  pin_cli
  cat <<NEXT

Three steps are left for you:
1. Click the shield in the menu bar and pick a route. A new install starts blocked.
2. In FlClash, add this override script and attach it to every profile:
   $src/flclash-relay.js
3. Turn on the firewall:
   sudo sh "$src/killswitch.sh" install
Then restart Claude Code.
NEXT
}

uninstall() {
  local label name
  for label in "$menu" "$core"; do
    launchctl bootout "$domain/$label" 2>/dev/null || true
    rm -f "$agents/$label.plist"
  done
  for name in "Claude Route.app local.claude-route" "Claude Browser.app local.claude-browser"; do
    if ours "$apps/${name% *}" "${name##* }"; then rm -rf "${apps:?}/${name% *}"; fi
  done
  cat <<NEXT
Removed the core service and both apps.
Kept: $dir (your nodes) and the browser profile.
Claude Code stays pinned to port 17896 and cannot connect until you restore $settings from its .bak copy.
Still to do by hand: detach the FlClash script, and run
   sudo sh "$src/killswitch.sh" remove
NEXT
}

case "${1:-}" in
  check | install | uninstall) "$1" ;;
  *) say "Usage: $0 check|install|uninstall" >&2; exit 2 ;;
esac
