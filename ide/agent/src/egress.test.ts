import assert from "node:assert/strict";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { test } from "node:test";
import { refusal } from "./egress.ts";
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
