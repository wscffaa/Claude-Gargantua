/**
 * Clash Party Fail-Closed PAC Template for claude-ip-shield (macOS Only).
 *
 * Served by Clash Party System Proxy (PAC mode) at:
 *   http://127.0.0.1:10000/pac
 *
 * Fail-closed invariant:
 *   - All 26 Anthropic, Claude Desktop, Claude Duet, OAuth, verification,
 *     telemetry, compliance, and FCM endpoints return ONLY CLAUDE_PROXY
 *     (PROXY 127.0.0.1:17896) with ZERO DIRECT fallback.
 *   - Keep mcp.stripe.com pinned here without breaking unrelated Stripe traffic;
 *     during Claude billing/checkout, align checkout.stripe.com and
 *     billing.stripe.com to the same clean region if needed.
 *   - Loopback, localhost, .local, and RFC1918/link-local/ULA private IPs stay
 *     DIRECT.
 *   - All other traffic uses Clash Party's active mixed port. The client
 *     renders %mixed-port% when it serves the PAC. A static copy uses 17890.
 *
 * IMPORTANT (LuLu v4.6.0+ with allowLocalHost=false):
 *   When using Clash Party PAC mode on macOS with LuLu allowLocalHost=false,
 *   add an exact `127.0.0.1:10000 -> Allow` rule ONLY for Claude, Claude Helper,
 *   and Claude Duet (Aibo) so Chromium/Electron/CFNetwork can fetch this PAC
 *   without falling back to (direct) and failing with net::ERR_INVALID_HANDLE.
 */

var CLAUDE_PROXY = "PROXY 127.0.0.1:17896";
var MIXED_PORT = "%mixed-port%";
if (!/^\d{1,5}$/.test(MIXED_PORT)) {
  MIXED_PORT = "17890";
}
var DEFAULT_PROXY = "PROXY 127.0.0.1:" + MIXED_PORT + "; SOCKS5 127.0.0.1:" + MIXED_PORT + "; DIRECT";

var CLAUDE_FAIL_CLOSED_DOMAINS = [
  "claude.ai",
  "claude.com",
  "anthropic.com",
  "claudeusercontent.com",
  "claudemcpclient.com",
  "claudemcpcontent.com",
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
  "challenges.cloudflare.com",
  "arkoselabs.com",
  "datadoghq.com",
  "statsig.com",
  "statsigapi.net",
  "growthbook.io",
  "intercom.io",
  "intercom.com"
];

function isPrivateOrLoopbackHost(host) {
  if (!host) {
    return true;
  }
  var h = host.toLowerCase();
  if (h.charAt(0) === "[" && h.charAt(h.length - 1) === "]") {
    h = h.slice(1, -1);
  }
  if (h === "localhost" || h === "127.0.0.1" || h === "::1" || h === "0:0:0:0:0:0:0:1") {
    return true;
  }
  if (h.indexOf(".") === -1 && h.indexOf(":") === -1) {
    return true;
  }
  if (h.length > 6 && h.slice(-6) === ".local") {
    return true;
  }
  // IPv6 link-local (fe80::/10) and Unique Local Addresses (fc00::/7)
  if (h.indexOf(":") !== -1) {
    if (
      h.indexOf("fe8") === 0 ||
      h.indexOf("fe9") === 0 ||
      h.indexOf("fea") === 0 ||
      h.indexOf("feb") === 0 ||
      h.indexOf("fc") === 0 ||
      h.indexOf("fd") === 0
    ) {
      return true;
    }
    return false;
  }
  // IPv4 loopback, RFC1918, RFC6598, and link-local literals
  if (/^\d+\.\d+\.\d+\.\d+$/.test(h)) {
    var parts = h.split(".");
    var a = parseInt(parts[0], 10);
    var b = parseInt(parts[1], 10);
    if (a === 127 || a === 10) {
      return true;
    }
    if ((a === 172 && b >= 16 && b <= 31) || (a === 100 && b >= 64 && b <= 127)) {
      return true;
    }
    if (a === 192 && b === 168) {
      return true;
    }
    if (a === 169 && b === 254) {
      return true;
    }
  }
  return false;
}

function matchesDomain(host, domain) {
  return host === domain || (host.length > domain.length && host.slice(-(domain.length + 1)) === "." + domain);
}

function FindProxyForURL(url, host) {
  var h = (host || "").toLowerCase();
  if (isPrivateOrLoopbackHost(h)) {
    return "DIRECT";
  }
  for (var i = 0; i < CLAUDE_FAIL_CLOSED_DOMAINS.length; i++) {
    if (matchesDomain(h, CLAUDE_FAIL_CLOSED_DOMAINS[i])) {
      return CLAUDE_PROXY;
    }
  }
  return DEFAULT_PROXY;
}
