// Where a provider request may go: only to a public host. A base URL that names this machine, a
// private, link-local (cloud metadata) or reserved address, or a name only a local resolver knows
// (a Compose service such as `paper` or `ledger`, `localhost`, `*.internal`) is refused when the
// agent is saved, and every request follows no redirect and connects only after the addresses its
// host resolves to are checked again: the check is the connection's own lookup, so a resolver that
// answers differently between check and connect (DNS rebinding) cannot slip a local address past
// it. The three providers are hosted services, and inside the IDE container 127.0.0.1 is the
// container itself, so no local model server is reachable this way.
import { lookup } from "node:dns/promises";
import { BlockList, isIP, type LookupFunction } from "node:net";
import { Agent, fetch as undiciFetch } from "undici";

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

const PUBLIC_HOST = "a provider URL must name a public host";

/** The lookup each provider connection makes: refused unless every address the host resolves to is public. */
const checkedLookup: LookupFunction = (hostname, options, callback) => {
  lookup(hostname, { ...options, all: true }).then((addresses) => {
    const local = addresses.find((a) => blockedAddress(a.address));
    if (local) return callback(new Error(`${PUBLIC_HOST}: ${hostname} resolves to ${local.address}`), "");
    if (!addresses.length) return callback(new Error(`${hostname} resolves to no address`), "");
    if (options.all) callback(null, addresses);
    else callback(null, addresses[0].address, addresses[0].family);
  }, (error: NodeJS.ErrnoException) => callback(error, ""));
};

const dispatcher = new Agent({ connect: { lookup: checkedLookup } });

/** fetch for provider requests: connects only to public addresses and never follows a redirect. */
export const providerFetch = (async (input, init) => {
  if (input instanceof Request) throw new Error("a provider request takes a URL and init, not a Request");
  const url = String(input);
  const reason = refusal(url);
  if (reason) throw new Error(`${PUBLIC_HOST}: ${reason}`);
  try {
    return await undiciFetch(url, { ...(init as object), redirect: "error", dispatcher });
  } catch (error) {
    // undici reports a refused connection as "fetch failed"; the refusal itself is its cause.
    const cause = (error as Error).cause;
    throw cause instanceof Error && cause.message.startsWith(PUBLIC_HOST) ? cause : error;
  }
}) as typeof fetch;
