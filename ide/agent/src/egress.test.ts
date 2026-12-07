import assert from "node:assert/strict";
import dns from "node:dns/promises";
import { createServer } from "node:http";
import { syncBuiltinESMExports } from "node:module";
import type { AddressInfo } from "node:net";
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

/** `provider.example` resolves to `addresses`, with no resolver asked. */
function resolving(t: TestContext, ...addresses: string[]) {
  t.mock.method(dns, "lookup", async () => addresses.map((address) => ({ address, family: address.includes(":") ? 6 : 4 })));
  syncBuiltinESMExports();
  t.after(() => { t.mock.restoreAll(); syncBuiltinESMExports(); });
}

test("a public name that resolves to a private address is refused before fetch", async (t) => {
  for (const local of ["10.0.0.5", "169.254.169.254", "::1"]) {
    resolving(t, "93.184.216.34", local);
    const sent = t.mock.method(globalThis, "fetch", async () => new Response("{}"));
    await assert.rejects(providerFetch("https://provider.example/v1/models"), (error: Error) => error.message.endsWith(`resolves to ${local}`), local);
    assert.equal(sent.mock.callCount(), 0, local);
    t.mock.restoreAll();
  }
});

test("a provider's redirect is not followed", async (t) => {
  let followed = 0;
  const server = createServer((req, res) => {
    if (req.url === "/v1/models") res.writeHead(302, { location: "/latest/meta-data" }).end();
    else { followed++; res.end("{}"); }
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  const { port } = server.address() as AddressInfo;
  resolving(t, "93.184.216.34");
  // The checked request reaches the local server in place of the public host it names.
  const fetch = globalThis.fetch;
  t.mock.method(globalThis, "fetch", (input: string, init?: RequestInit) => fetch(input.replace("https://provider.example", `http://127.0.0.1:${port}`), init));
  try {
    await assert.rejects(providerFetch("https://provider.example/v1/models"));
    assert.equal(followed, 0);
  } finally {
    server.close();
  }
});
