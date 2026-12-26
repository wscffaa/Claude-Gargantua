/**
 * FlClash override script: hand Claude traffic captured by TUN to the dedicated
 * core on 127.0.0.1:17896. Nodes, groups and other rules stay as they were.
 * Attach it to every profile you switch between.
 */
const RELAY_PORT = 17896;
const PROCESSES = ["Claude", "Claude Helper", "Aibo", "claude"];
const DOMAINS = [
  "anthropic.com",
  "claude.ai",
  "claude.com",
  "claudeusercontent.com",
  "claudemcpclient.com",
  "claudemcpcontent.com",
];
// Published Anthropic ranges, for clients that connect by address.
const RANGES = ["IP-CIDR,160.79.104.0/23", "IP-CIDR6,2607:6bc0::/48"];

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
    ...DOMAINS.map((item) => `DOMAIN-SUFFIX,${item}`),
  ];
  config.proxies = [
    ...proxies,
    { name, type: "socks5", server: "127.0.0.1", port: RELAY_PORT, udp: false },
  ];
  config.rules = [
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
