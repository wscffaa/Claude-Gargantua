#!/bin/sh
# FlClash Layer 3: block direct connections to Anthropic's published inbound address ranges with pf.
# TUN interfaces stay allowed. Usage: sudo sh killswitch.sh install|status|remove
# Contributed by @lucasmen9527.
set -eu
PATH=/usr/bin:/bin:/usr/sbin:/sbin
label=local.claude-egress.killswitch
anchor=com.apple/250.ClaudeEgress # evaluated by the stock /etc/pf.conf
dir="/Library/Application Support/claude-egress"
plist="/Library/LaunchDaemons/$label.plist"

tuns() { i=0; while [ $i -lt 32 ]; do echo "utun$i"; i=$((i + 1)); done; }

rules() {
  cat <<RULES
table <claude> const { 160.79.104.0/23, 153.61.224.0/22, 2607:6bc0::/48 }
pass out quick on { $(tuns | tr '\n' ' ')} to <claude>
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
    <string>/sbin/pfctl -s info 2&gt;/dev/null | /usr/bin/grep -q '^Status: Enabled' || /sbin/pfctl -E; /sbin/pfctl -a $anchor -f "$dir/pf.rules"</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>300</integer>
</dict></plist>
PLIST
}

# Print the first name from the arguments that an unconditional anchor rule on stdin points at,
# "quick" if a quick rule comes first, or nothing.
first_anchor() {
  awk -v names=" $* " '
    $1 == "anchor" && $2 ~ /^".+"$/ && (NF == 2 || (NF == 3 && $3 == "all")) {
      name = substr($2, 2, length($2) - 2)
      if (index(names, " " name " ")) { print name; exit }
    }
    / quick( |$)/ { print "quick"; exit }
  '
}

unverified() {
  echo "Could not be verified: $*"
  return 1
}

# Succeed only when pf is enabled, outbound traffic provably reaches $anchor, and $anchor holds
# exactly the rules above. Any conditional, extended, or unreadable ruleset counts as unverified.
status_check() {
  status_line="$(pfctl -s info 2>/dev/null | grep '^Status:')" || unverified "cannot read the pf status" || return 1
  echo "$status_line"
  case "$status_line" in
    "Status: Enabled"*) ;;
    *) unverified "pf is not enabled"; return 1 ;;
  esac

  # The root ruleset reaches the anchor directly or through its parent, com.apple.
  parent="${anchor%%/*}"
  root_rules="$(pfctl -s rules 2>/dev/null)" || unverified "cannot read the root rules" || return 1
  found="$(printf '%s\n' "$root_rules" | first_anchor "$anchor" "/$anchor" "$parent/*" "/$parent/*" "$parent" "/$parent")"
  if [ "${found#/}" = "$parent" ]; then
    parent_rules="$(pfctl -a "$parent" -s rules 2>/dev/null)" || unverified "cannot read anchor $parent" || return 1
    found="$(printf '%s\n' "$parent_rules" | first_anchor "${anchor#*/}" "*" "/$anchor" "/$parent/*")"
  fi
  case "$found" in
    "") unverified "no unconditional rule leads to anchor $anchor"; return 1 ;;
    quick) unverified "an earlier quick rule may bypass anchor $anchor"; return 1 ;;
  esac

  # pfctl prints one rule per interface and adds "from any", "flags S/SA" and "keep state".
  anchor_rules="$(pfctl -a "$anchor" -s rules 2>/dev/null)" || unverified "cannot read anchor $anchor" || return 1
  actual="$(printf '%s\n' "$anchor_rules" | sed -E -e 's/ +/ /g' -e 's/^ | $//g' -e '/^$/d' -e 's/ from any / /' -e 's| flags S/SA||' -e 's/ keep state//')"
  block="block return out quick to <claude>"
  expected="$(tuns | sed 's/.*/pass out quick on & to <claude>/'; echo "$block")"
  if [ "$(printf '%s\n' "$actual" | tail -n 1)" != "$block" ] ||
    [ "$(printf '%s\n' "$actual" | sort)" != "$(printf '%s\n' "$expected" | sort)" ]; then
    unverified "anchor $anchor does not hold exactly this script's rules"
    return 1
  fi
  printf '%s\n' "$anchor_rules" | grep '^block'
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
    status_check
    ;;
  remove)
    launchctl bootout "system/$label" 2>/dev/null || true
    pfctl -a "$anchor" -F all 2>/dev/null
    rm -f "$plist" "$dir/pf.rules"
    rmdir "$dir" 2>/dev/null || true
    echo "Removed. pf itself was left enabled."
    ;;
esac
