# iPhone Shadowrocket Companion Guide (Claude iOS & Claude Duet iOS)

Use this companion guide when running the **Claude iOS App** or **Claude Duet (`Aibo`) iOS App** on iPhone alongside the primary macOS four-layer shield. The sanitized configuration template lives at `templates/shadowrocket-iphone.conf`.

## Honest Security Boundary (iOS vs. macOS)

iOS does **not** allow a LuLu-style per-app kernel firewall (`*:* -> Block` per binary). Shadowrocket provides **rule-level fail-closed protection** (`fallback` group ending in `REJECT`, `ipv6 = false`, `block-quic = all-proxy`, and `udp-policy-not-supported-behaviour = REJECT`) while the Shadowrocket VPN tunnel is connected.

Because there is no kernel per-app kill switch on iOS, this companion setup is not 100% equivalent to the macOS four-layer shield. If the Shadowrocket VPN tunnel disconnects during an app switch or cellular/Wi-Fi handoff without `Connect On Demand` enabled, iOS can send background app traffic directly over cellular or Wi-Fi.

## Step-by-Step Setup

1. Make sure your clean supported-region residential proxy nodes are already added and working in Shadowrocket. Keep unrelated AI tools (`githubcopilot.com`, `grok.com`, `x.ai`) in separate groups (`Dev/Cloud`, `General`, or `OpenAI/Google AI`) so your dedicated Claude IP stays clean.
2. Copy `templates/shadowrocket-iphone.conf` and replace `YOUR_PRIMARY_US_NODE`, `YOUR_BACKUP_US_NODE`, `YOUR_RESIDENTIAL_POOL_NODE_1`, `YOUR_GENERAL_NODE`, `YOUR_DEV_CLOUD_NODE`, and `YOUR_OTHER_AI_NODE` with your actual node names in Shadowrocket. Keep `REJECT` as the final entry in `🔒 Anthropic` (never `DIRECT`).
3. Open Shadowrocket → **Config** → import your edited `.conf` file → tap it → **Use Config**.
4. On Shadowrocket's Home tab, set **Global Routing** to **Config** (never `Direct`).
5. Open **Settings** → **Latency** → **Test Method** → **CONNECT** so fallback health checks validate real TCP proxy reachability rather than ICMP ping.
6. Open **Settings** → **On Demand** → turn **Connect On Demand** ON so Wi-Fi/cellular transitions and background wakes keep the VPN tunnel active before Claude or Claude Duet opens sockets.
7. Open iOS **Settings** → **Apple Account** → **iCloud** → **Private Relay** and turn it OFF (or disable it on your active networks). iCloud Private Relay conflicts with Shadowrocket rule routing and can split Safari/WebView IPs from your `🔒 Anthropic` exit.

## Claude Duet iOS & App Store / Apple ID Notes

- Claude Duet on iOS (`Aibo`) syncs Channels with macOS Claude Duet. Pin both your Mac (`127.0.0.1:17896` in Clash Party) and your iPhone (`🔒 Anthropic` in Shadowrocket) to the same clean supported region so cross-device sessions do not jump geographies.
- Do **not** add `apple.com` or Sign in with Apple domains to `🔒 Anthropic`. Routing Apple services through a dedicated residential proxy slows App Store/iCloud downloads and can trigger unnecessary Apple ID security checks.
- `templates/shadowrocket-iphone.conf` pins `stripe.com`, `stripe.network`, and `stripecdn.com` to `🔒 Anthropic` so in-app or mobile web Claude checkout does not fail Stripe Radar IP checks. If you use Stripe for unrelated apps on the same iPhone, narrow those three rules to `checkout.stripe.com` and `billing.stripe.com`.

## Pre-Launch Verification (Safari)

Before opening Claude or Claude Duet after any network change, connect Shadowrocket and open `https://ip.net.coffee/claude/` in Safari:

1. Confirm the egress IP matches your intended clean residential node in `🔒 Anthropic`.
2. Confirm Trust Score is clean and DNS resolution does not leak your local ISP resolver.
3. Confirm WebRTC UDP does not expose your local ISP IP (public STUN ports `3478` and `19302` are rejected after the local CIDR exceptions) and IPv6 is disabled (`ipv6 = false`).
4. Only after Safari passes, launch the Claude iOS App or Claude Duet iOS App.
