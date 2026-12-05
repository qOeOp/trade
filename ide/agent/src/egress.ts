// Where a provider request may go: only to a public host. A base URL that names this machine, a
// private, link-local (cloud metadata) or reserved address, or a name only a local resolver knows
// (a Compose service such as `paper` or `ledger`, `localhost`, `*.internal`) is refused when the
// agent is saved, and every request checks the addresses its host resolves to again before it is
// sent and follows no redirect. The three providers are hosted services, and inside the IDE
// container 127.0.0.1 is the container itself, so no local model server is reachable this way.
import { lookup } from "node:dns/promises";
import { BlockList, isIP } from "node:net";

// Two lists: a BlockList checks an IPv4 address against its IPv6 rules too (as ::ffff:a.b.c.d).
const blocked4 = new BlockList();
const blocked6 = new BlockList();
for (const [net, bits] of [
  ["0.0.0.0", 8], ["10.0.0.0", 8], ["100.64.0.0", 10], ["127.0.0.0", 8], ["169.254.0.0", 16], ["172.16.0.0", 12],
  ["192.0.0.0", 24], ["192.168.0.0", 16], ["198.18.0.0", 15], ["224.0.0.0", 3],
] as const) blocked4.addSubnet(net, bits, "ipv4");
for (const [net, bits] of [["::", 96], ["::ffff:0:0", 96], ["64:ff9b::", 96], ["fc00::", 7], ["fe80::", 10], ["ff00::", 8]] as const)
  blocked6.addSubnet(net, bits, "ipv6");

const LOCAL_NAME = /(^|\.)(localhost|localdomain|local|internal|lan|home\.arpa)$/;

const bare = (hostname: string) => hostname.replace(/^\[|\]$/g, "").replace(/\.$/, "").toLowerCase();

function blockedAddress(address: string): boolean {
  const family = isIP(address);
  return family === 4 ? blocked4.check(address, "ipv4") : family === 6 ? blocked6.check(address, "ipv6") : true;
}

/** Why a provider base URL is refused, or null when it names a public host. */
export function refusal(url: string): string | null {
  let host: string;
  try { host = bare(new URL(url).hostname); } catch { return "it is not a URL"; }
  if (isIP(host)) return blockedAddress(host) ? `${host} is a local, private or reserved address` : null;
  if (!host.includes(".") || LOCAL_NAME.test(host)) return `${host} is not a public host name`;
  return null;
}

/** fetch for provider requests: refused unless every address the host resolves to is public; never follows a redirect. */
export const providerFetch: typeof fetch = async (input, init) => {
  const url = input instanceof Request ? input.url : String(input);
  const reason = refusal(url);
  if (reason) throw new Error(`a provider URL must name a public host: ${reason}`);
  const host = bare(new URL(url).hostname);
  if (!isIP(host)) {
    const addresses = await lookup(host, { all: true });
    const local = addresses.find((a) => blockedAddress(a.address));
    if (local) throw new Error(`a provider URL must name a public host: ${host} resolves to ${local.address}`);
  }
  return fetch(input, { ...init, redirect: "error" });
};
