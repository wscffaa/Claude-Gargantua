/**
 * Clash Party JavaScript Override for claude-ip-shield (recommended primary override).
 *
 * Replace CLAUDE_GROUP and every placeholder in CLAUDE_PROXIES with two distinct, exclusive static proxy
 * node names defined under config.proxies before binding this override to your
 * active Clash Party profile. Use exclusive nodes without dialer-proxy.
 * Keep provider groups, shared nodes and shared residential pools separate.
 *
 * Explicit lockdown mode: set CLAUDE_PROXIES = [] to emit ["REJECT"] only (all
 * Claude egress blocked). Leaving any <YOUR_...> placeholder unreplaced throws an
 * Error immediately so misconfigured profiles fail loud instead of silently loading.
 *
 * The only enabled route is primary, then backup, then REJECT. On mihomo
 * v1.19.34 the group retries the primary when every probe fails. A dead
 * primary tunnel fails the request. Use explicit lockdown to reject all traffic.
 */

const CLAUDE_GROUP = "<YOUR_CLAUDE_FAIL_CLOSED_GROUP>";
const CLAUDE_PORT = 17896;
const CLAUDE_PROXIES = [
  "<YOUR_CLEAN_RESIDENTIAL_NODE_1>",
  "<YOUR_CLEAN_RESIDENTIAL_NODE_2>",
];

const PLACEHOLDER_RE = /<YOUR_[^>]+>/;
const BUILTIN_OUTBOUNDS = new Set(["DIRECT", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE", "GLOBAL"]);
const DISALLOWED_TYPES = new Set(["direct", "dns", "reject", "pass"]);

function assertNoPlaceholder(value, label) {
  if (typeof value !== "string" || !value.trim() || PLACEHOLDER_RE.test(value)) {
    throw new Error(
      `claude-ip-shield: unreplaced placeholder in ${label}; configure your actual proxy group/node names before enabling this override`
    );
  }
}

function buildFailClosedProxies(candidates, availableProxies = null) {
  if (!Array.isArray(candidates)) {
    throw new Error("claude-ip-shield: CLAUDE_PROXIES must be an array (use [] for explicit lockdown mode)");
  }

  if (candidates.length === 0) {
    return ["REJECT"];
  }
  if (candidates.length !== 2 || candidates[0] === candidates[1]) {
    throw new Error("claude-ip-shield: configure exactly two distinct dedicated nodes (primary and backup)");
  }

  for (const name of candidates) {
    assertNoPlaceholder(name, "CLAUDE_PROXIES");
    if (BUILTIN_OUTBOUNDS.has(name.toUpperCase())) {
      throw new Error("claude-ip-shield: built-in outbounds are not dedicated proxy nodes");
    }
    if (!availableProxies || !availableProxies.has(name)) {
      throw new Error("claude-ip-shield: a dedicated proxy node was not found in config.proxies");
    }
    const proxy = availableProxies.get(name);
    if (DISALLOWED_TYPES.has(String(proxy.type).toLowerCase())) {
      throw new Error("claude-ip-shield: direct and other non-proxy outbound types are not allowed");
    }
    if (proxy["dialer-proxy"] != null) {
      throw new Error("claude-ip-shield: dedicated proxy nodes must not set dialer-proxy");
    }
  }
  return [...candidates, "REJECT"];
}

function buildTopRules(groupName) {
  // Reject UDP for every matched Claude process and domain before the group
  // rules. mihomo skips a matched outbound that does not support UDP and keeps
  // evaluating later rules (tunnel/tunnel.go), so UDP/443-only rules would let
  // other matched UDP fall through to everyday proxy rules.
  const matchers = [
    "PROCESS-NAME,Claude",
    "PROCESS-NAME,Claude Helper",
    "PROCESS-NAME,Aibo",
    "PROCESS-NAME,claude",
    "PROCESS-NAME,claude.exe",
    "PROCESS-PATH-REGEX,.*/Claude/claude-code/.*",
    "DOMAIN-SUFFIX,anthropic.com",
    "DOMAIN-SUFFIX,claude.ai",
    "DOMAIN-SUFFIX,claude.com",
    "DOMAIN-SUFFIX,claudeusercontent.com",
    "DOMAIN-SUFFIX,claudemcpclient.com",
    "DOMAIN-SUFFIX,claudemcpcontent.com",
    "DOMAIN-SUFFIX,challenges.cloudflare.com",
    "DOMAIN-SUFFIX,arkoselabs.com",
    "DOMAIN-SUFFIX,datadoghq.com",
    "DOMAIN-SUFFIX,statsig.com",
    "DOMAIN-SUFFIX,statsigapi.net",
    "DOMAIN-SUFFIX,growthbook.io",
    "DOMAIN-SUFFIX,intercom.io",
    "DOMAIN-SUFFIX,intercom.com",
    "DOMAIN-SUFFIX,siftscience.com",
    "DOMAIN-SUFFIX,net.coffee",
    "DOMAIN-SUFFIX,hcaptcha.com",
    "DOMAIN-SUFFIX,accounts.google.com",
    "DOMAIN-SUFFIX,waa-pa.clients6.google.com",
    "DOMAIN-SUFFIX,fcmtoken.googleapis.com",
    "DOMAIN-SUFFIX,firebaseinstallations.googleapis.com",
    "DOMAIN-SUFFIX,firebaselogging.googleapis.com",
    "DOMAIN-SUFFIX,iid.googleapis.com",
    "DOMAIN-SUFFIX,device-provisioning.googleapis.com",
    "DOMAIN-SUFFIX,crashlyticsreports-pa.googleapis.com",
    "DOMAIN-SUFFIX,mcp.stripe.com",
  ];

  // Put local address exceptions before the public STUN block. Keep explicit
  // x.ai, grok.com and githubcopilot.com rules before generic AI rulesets in
  // the general profile, with their own non-Claude destinations.
  return [
    "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
    "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
    "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",
    "IP-CIDR,169.254.0.0/16,DIRECT,no-resolve",
    "IP-CIDR6,::1/128,DIRECT,no-resolve",
    "IP-CIDR6,fc00::/7,DIRECT,no-resolve",
    "IP-CIDR6,fe80::/10,DIRECT,no-resolve",
    "DST-PORT,3478,REJECT",
    "DST-PORT,19302,REJECT",
    ...matchers.map((matcher) => `AND,((NETWORK,UDP),(${matcher})),REJECT`),
    ...matchers.map((matcher) => `${matcher},${groupName}`),
  ];
}

function main(config, opts = {}) {
  const groupName = opts.group !== undefined ? opts.group : CLAUDE_GROUP;
  const proxyCandidates = opts.proxies !== undefined ? opts.proxies : CLAUDE_PROXIES;
  const port = opts.port !== undefined ? opts.port : CLAUDE_PORT;

  assertNoPlaceholder(groupName, "CLAUDE_GROUP");

  const next = config && typeof config === "object" ? { ...config } : {};

  let availableProxies = null;
  const hasProxies = Array.isArray(next.proxies) && next.proxies.length > 0;

  if (hasProxies) {
    availableProxies = new Map(
      next.proxies
        .filter((p) => p && typeof p.name === "string" && p.name.length > 0)
        .map((p) => [p.name, p])
    );
  } else if (Array.isArray(proxyCandidates) && proxyCandidates.length > 0) {
    throw new Error(
      "claude-ip-shield: cannot validate CLAUDE_PROXIES because static config.proxies is missing or empty (mihomo resolves proxies: only against config.proxies; use CLAUDE_PROXIES = [] for explicit lockdown mode)"
    );
  }

  const resolvedProxies = buildFailClosedProxies(proxyCandidates, availableProxies);

  // 1. Inject or replace the dedicated loopback listener pinned to groupName.
  const existingListeners = Array.isArray(next.listeners) ? next.listeners : [];
  const filteredListeners = existingListeners.filter(
    (item) => item && item.name !== "claude-only" && item.port !== port
  );
  next.listeners = [
    ...filteredListeners,
    {
      name: "claude-only",
      type: "mixed",
      port,
      listen: "127.0.0.1",
      udp: false,
      proxy: groupName,
    },
  ];

  // 2. Inject or update the fail-closed fallback proxy group ending with REJECT.
  const existingGroups = Array.isArray(next["proxy-groups"]) ? next["proxy-groups"] : [];
  const filteredGroups = existingGroups.filter((g) => g && g.name !== groupName);
  next["proxy-groups"] = [
    {
      name: groupName,
      type: "fallback",
      url: "https://api.anthropic.com/v1/models",
      interval: 120,
      "empty-fallback": "REJECT",
      proxies: resolvedProxies,
    },
    ...filteredGroups,
  ];

  // 3. Prepend top rules idempotently without duplicating existing entries.
  const topRules = buildTopRules(groupName);
  const topSet = new Set(topRules);
  const existingRules = Array.isArray(next.rules) ? next.rules : [];
  next.rules = [
    ...topRules,
    ...existingRules.filter((rule) => !topSet.has(rule)),
  ];

  return next;
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { main, buildFailClosedProxies, buildTopRules, CLAUDE_GROUP, CLAUDE_PORT };
}
