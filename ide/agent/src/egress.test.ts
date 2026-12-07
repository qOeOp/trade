import assert from "node:assert/strict";
import dnsCallbacks from "node:dns";
import dns from "node:dns/promises";
import { createServer } from "node:http";
import { syncBuiltinESMExports } from "node:module";
import { BlockList, type AddressInfo } from "node:net";
import { test, type TestContext } from "node:test";
import { providerFetch, refusal } from "./egress.ts";
import { listModels } from "./providers.ts";

test("public hosts and addresses pass", () => {
  for (const url of ["https://api.openai.com/v1", "https://8.8.8.8/v1", "https://[2606:4700::1111]/v1"]) assert.equal(refusal(url), null, url);
});

test("a stored local base URL is never requested", async () => {
  let hits = 0;
  const server = createServer((_, res) => { hits++; res.end('{"data":[{"id":"secret-metadata"}]}'); });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  const { port } = server.address() as AddressInfo;
  try {
    await assert.rejects(listModels({ provider: "openai", baseURL: `http://127.0.0.1:${port}`, key: "sk-test-1234" }), /public host/);
    assert.equal(hits, 0);
  } finally {
    server.close();
  }
});

/** `provider.example` resolves to each answer in turn (the last one from then on), with no resolver asked. */
function resolving(t: TestContext, ...answers: string[][]) {
  const asked = t.mock.method(dns, "lookup", async () =>
    (answers[Math.min(asked.mock.callCount(), answers.length - 1)]).map((address) => ({ address, family: address.includes(":") ? 6 : 4 })));
  syncBuiltinESMExports();
  t.after(() => { t.mock.restoreAll(); syncBuiltinESMExports(); });
  return asked;
}

/** A local HTTP server counting the requests it answers; closed when the test ends. */
async function localServer(t: TestContext, handle: (url: string, res: import("node:http").ServerResponse) => void) {
  const server = createServer((req, res) => handle(req.url ?? "", res));
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  t.after(() => { server.closeAllConnections(); server.close(); });
  return (server.address() as AddressInfo).port;
}

test("a public name that resolves to a private address is refused before it connects", async (t) => {
  for (const local of ["10.0.0.5", "169.254.169.254", "::1"]) {
    resolving(t, ["93.184.216.34", local]);
    await assert.rejects(providerFetch("https://provider.example/v1/models"), (error: Error) => error.message.endsWith(`resolves to ${local}`), local);
    t.mock.restoreAll();
  }
});

test("a connection goes to the address that was checked, not to a second answer for the same host", async (t) => {
  let hits = 0;
  const port = await localServer(t, (_, res) => { hits++; res.end("{}"); });
  // The check sees a public (documentation, unrouted) address; any other lookup of the host would
  // answer loopback, as a rebinding resolver does on its second answer.
  resolving(t, ["192.0.2.1"]);
  t.mock.method(dnsCallbacks, "lookup", (_host: string, options: unknown, callback: (...args: unknown[]) => void) => {
    const done = typeof options === "function" ? options as typeof callback : callback;
    if (typeof options === "object" && (options as { all?: boolean }).all) done(null, [{ address: "127.0.0.1", family: 4 }]);
    else done(null, "127.0.0.1", 4);
  });
  await assert.rejects(providerFetch(`http://provider.example:${port}/v1/models`, { signal: AbortSignal.timeout(300) }));
  assert.equal(hits, 0);
});

test("a provider's redirect is not followed", async (t) => {
  let followed = 0;
  const port = await localServer(t, (url, res) => {
    if (url === "/v1/models") res.writeHead(302, { location: "/latest/meta-data" }).end();
    else { followed++; res.end("{}"); }
  });
  // The local server stands in for a public host: its address passes the check here.
  resolving(t, ["127.0.0.1"]);
  t.mock.method(BlockList.prototype, "check", () => false);
  await assert.rejects(providerFetch(`http://provider.example:${port}/v1/models`));
  assert.equal(followed, 0);
});
