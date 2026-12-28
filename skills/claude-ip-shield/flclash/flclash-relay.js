/**
 * FlClash Layer 1 override script: hand Claude traffic captured by TUN to the
 * dedicated core on 127.0.0.1:17896. Nodes, groups and other rules stay as they
 * were. Attach it to every profile you switch between.
 *
 * The dedicated core owns outbound selection. Its fallback can retry the
 * primary after all probes fail. The outer Block option rejects all traffic.
 *
 * Covers the same process and domain rules as the Clash Party overrides,
 * plus Anthropic's published inbound CIDR ranges. Local/private destinations
 * stay direct before public STUN ports are rejected. Put x.ai, grok.com and
 * githubcopilot.com before generic AI rulesets in the general profile.
 *
 * Contributed by @lucasmen9527.
 */
const RELAY_PORT = 17896;
const PROCESSES = [
  "Claude",
  "Claude Helper",
  "Aibo",
  "claude",
  "claude.exe",
];
const PROCESS_PATH_REGEXES = [
  ".*/Claude/claude-code/.*",
];
const DOMAINS = [
  "anthropic.com",
  "claude.ai",
  "claude.com",
  "claudeusercontent.com",
  "claudemcpclient.com",
  "claudemcpcontent.com",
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
];
// Published Anthropic inbound ranges, for clients that connect by address.
// Source: https://platform.claude.com/docs/en/api/ip-addresses#inbound-ip-addresses (checked 2026-12-27).
const RANGES = [
  "IP-CIDR,160.79.104.0/23",
  "IP-CIDR,153.61.224.0/22",
  "IP-CIDR6,2607:6bc0::/48",
];

function main(config) {
  const proxies = config.proxies || [];
  const groups = config["proxy-groups"] || [];
  const ports = ["port", "socks-port", "mixed-port", "redir-port", "tproxy-port"];
  if (
    ports.some((key) => Number(config[key]) === RELAY_PORT) ||
    (config.listeners || []).some((item) => Number(item.port) === RELAY_PORT)
  ) {
    throw new Error(`Port ${RELAY_PORT} must stay reserved for the dedicated Claude core`);
  }

  const taken = new Set([...proxies, ...groups].map((item) => item.name));
  let name = "claude-relay";
  while (taken.has(name)) name += "-local";

  const targets = [
    ...PROCESSES.map((item) => `PROCESS-NAME,${item}`),
    ...PROCESS_PATH_REGEXES.map((item) => `PROCESS-PATH-REGEX,${item}`),
    ...DOMAINS.map((item) => `DOMAIN-SUFFIX,${item}`),
  ];
  config.proxies = [
    ...proxies,
    { name, type: "socks5", server: "127.0.0.1", port: RELAY_PORT, udp: false },
  ];
  config.rules = [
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
    // mihomo skips a matched outbound without UDP support and keeps evaluating
    // later rules, so UDP must be rejected before the relay rules.
    ...targets.map((item) => `AND,((NETWORK,UDP),(${item})),REJECT`),
    ...RANGES.map((item) => `AND,((NETWORK,UDP),(${item},no-resolve)),REJECT`),
    ...targets.map((item) => `${item},${name}`),
    ...RANGES.map((item) => `${item},${name},no-resolve`),
    ...(config.rules || []),
  ];
  return config;
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { main };
}
