import assert from "node:assert/strict";
import { test } from "node:test";
import { every, Host, HttpError } from "./fetching.ts";

test("a 429 or 418 pauses every request to that host for its Retry-After, at least a minute", async () => {
  let now = 0, calls = 0;
  const answers = [new Response("", { status: 418, headers: { "retry-after": "120" } }), new Response("{\"ok\":1}")];
  const host = new Host("https://fapi.example", async () => { calls++; return answers.shift()!; }, () => now);
  await assert.rejects(host.json("/a"), (e) => e instanceof HttpError && /answered 418, paused 120 s/.test(e.message));
  assert.equal(host.wait(), 120_000);
  await assert.rejects(host.json("/b"), /paused/);
  assert.equal(calls, 1);  // the paused request never left
  now = 120_000;
  assert.deepEqual(await host.json("/b"), { ok: 1 });
  const quick = new Host("https://api.example", async () => new Response("", { status: 429 }), () => 0);
  await assert.rejects(quick.json("/c"));
  assert.equal(quick.wait(), 60_000);
});

test("a host with a weight cap waits for the next minute once the weight it reports reaches the cap", async () => {
  const now = 59_950;  // 50 ms before the minute turns
  const weighed = (used: number) => new Response("{}", { headers: { "x-mbx-used-weight-1m": String(used) } });
  const timed = async (host: Host) => { const t = performance.now(); await host.json("/x"); return performance.now() - t; };
  const capped = new Host("https://fapi.example", async () => weighed(600), () => now, 600);
  await capped.json("/first");
  assert.ok(await timed(capped) >= 40);
  const under = new Host("https://fapi.example", async () => weighed(599), () => now, 600);
  await under.json("/first");
  assert.ok(await timed(under) < 40);
});

test("a response's weight header counts only when present: one without it keeps the weight reached", async () => {
  const now = 59_950;  // 50 ms before the minute turns
  const answers = [new Response("{}", { headers: { "x-mbx-used-weight-1m": "600" } }), new Response("{}"), new Response("{}")];
  const host = new Host("https://fapi.example", async () => answers.shift()!, () => now, 600);
  await host.json("/first");
  await host.json("/no-header");
  const t = performance.now();
  await host.json("/third");
  assert.ok(performance.now() - t >= 40, "still at the cap: the request waits for the next minute");
});

test("an answer other than 2xx is refused with its status, never read as data", async () => {
  const host = new Host("https://api.example", async () => new Response("{\"error\":\"down\"}", { status: 503 }), () => 0);
  await assert.rejects(host.json("/v1/x?symbol=BTC"), (e) => e instanceof HttpError && e.message === "https://api.example/v1/x answered 503");
  await assert.rejects(host.text("/rss"), (e) => e instanceof HttpError && /answered 503/.test(e.message));
  assert.equal(host.wait(), 0, "only a 429 or 418 pauses the host");
});

test("a query is posted as JSON; without one the request is a plain GET", async () => {
  const sent: RequestInit[] = [];
  const host = new Host("https://api.example", async (_url, init) => { sent.push(init); return new Response("{}"); }, () => 0);
  await host.json("/info", { type: "metaAndAssetCtxs" });
  await host.json("/tickers");
  assert.deepEqual([sent[0]!.method, sent[0]!.body], ["POST", "{\"type\":\"metaAndAssetCtxs\"}"]);
  assert.equal(sent[1]!.method, undefined);
});

test("a schedule waits out only its own host's pause: a paused Binance does not hold another source's task", async () => {
  const paused = new Host("https://fapi.example", async () => new Response("", { status: 429 }), () => 0);
  await assert.rejects(paused.json("/x"));
  const waited = async (host?: Host) => {
    let slept = -1;
    await every(1000, async () => {}, host, async (ms) => { slept = ms; throw new Error("stop"); }).catch(() => {});
    return slept;
  };
  assert.ok(await waited() <= 1000);
  assert.ok(await waited(paused) >= 60_000);
});

test("a 200 whose code is not zero is a refusal; every exchange's own zero, or no code, is an answer (#6959)", async () => {
  const answering = (body: unknown) => new Host("https://api.example", async () => Response.json(body)).json("/x?q=1");
  await assert.rejects(answering({ retCode: 10006, retMsg: "Too many visits!", result: {} }), { message: "https://api.example/x refused: 10006 Too many visits!" });
  await assert.rejects(answering({ code: "50011", msg: "Too Many Requests", data: [] }), HttpError);
  for (const body of [{ retCode: 0 }, { code: "0" }, { code: "00000" }, { code: "000000", message: null }, { data: [] }, [], null]) assert.deepEqual(await answering(body), body);
});
