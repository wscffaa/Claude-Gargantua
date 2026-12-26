#!/bin/sh
# Block direct connections to Anthropic's published address ranges with pf.
# TUN interfaces stay allowed. Usage: sudo sh killswitch.sh install|status|remove
set -eu
PATH=/usr/bin:/bin:/usr/sbin:/sbin
label=local.claude-egress.killswitch
anchor=com.apple/250.ClaudeEgress # evaluated by the stock /etc/pf.conf
dir="/Library/Application Support/claude-egress"
plist="/Library/LaunchDaemons/$label.plist"

rules() {
  tun=$(i=0; while [ $i -lt 32 ]; do printf 'utun%d ' $i; i=$((i + 1)); done)
  cat <<RULES
table <claude> const { 160.79.104.0/23, 2607:6bc0::/48 }
pass out quick on { $tun} to <claude>
block return out quick to <claude>
RULES
}

daemon() {
  cat <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array>
    <string>/bin/sh</string><string>-c</string>
    <string>/sbin/pfctl -s info 2&gt;/dev/null | /usr/bin/grep -q 'Status: Enabled' || /sbin/pfctl -E; /sbin/pfctl -a $anchor -f "$dir/pf.rules"</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>300</integer>
</dict></plist>
PLIST
}

case "${1:-}" in
  print-rules) rules; exit ;;
  print-daemon) daemon; exit ;;
  install | status | remove) ;;
  *) echo "Usage: sudo sh $0 install|status|remove" >&2; exit 2 ;;
esac
[ "$(id -u)" = 0 ] || { echo "Run with sudo" >&2; exit 1; }

case "$1" in
  install)
    umask 022
    mkdir -p "$dir"
    chown root:wheel "$dir"
    rules > "$dir/pf.rules"
    pfctl -n -a "$anchor" -f "$dir/pf.rules"
    launchctl bootout "system/$label" 2>/dev/null || true
    daemon > "$plist"
    chown root:wheel "$dir/pf.rules" "$plist"
    plutil -lint "$plist"
    launchctl bootstrap system "$plist"
    sleep 2
    pfctl -a "$anchor" -s rules 2>/dev/null | grep '^block'
    ;;
  status)
    pfctl -s info 2>/dev/null | grep Status
    pfctl -a "$anchor" -s rules 2>/dev/null | grep '^block' || { echo "Rules not loaded"; exit 1; }
    ;;
  remove)
    launchctl bootout "system/$label" 2>/dev/null || true
    pfctl -a "$anchor" -F all 2>/dev/null
    rm -f "$plist" "$dir/pf.rules"
    rmdir "$dir" 2>/dev/null || true
    echo "Removed. pf itself was left enabled."
    ;;
esac
