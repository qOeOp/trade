// The service itself (main.ts) against exchanges played from fixtures/ on a clock the test moves: what one source's
// refusal, unreadable message or silence does to what the page reads, its own and the other sources'.
import assert from "node:assert/strict";
import { createServer, get } from "node:http";
import type { AddressInfo } from "node:net";
import { after, mock, test } from "node:test";
import type { CoinDetail, Snapshot } from "./contract.ts";
import { fixture } from "./fixture.ts";

const MINUTE = 60_000;
const LISTED: Record<string, unknown> = {
  "/fapi/v1/exchangeInfo": fixture("exchangeInfo.json"), "/fapi/v1/fundingInfo": fixture("fundingInfo.json"),
  "/fapi/v1/ticker/24hr": fixture("ticker24hr.json"), "/fapi/v1/premiumIndex": fixture("premiumIndex.json"),
  "/v5/market/tickers": fixture("bybitTickers.json"),
  "/api/v5/public/open-interest": fixture("okxOpenInterest.json"), "/api/v5/public/funding-rate": fixture("okxFunding.json"),
  "/api/v5/public/instruments": fixture("okxInstruments.json"), "/api/v5/public/liquidation-orders": { code: "0", data: [] },
  "/api/v2/mix/market/tickers": fixture("bitgetTickers.json"), "/api/v2/mix/market/contracts": fixture("bitgetContracts.json"),
  "/api/v3/derivatives/exchanges/binance_futures": fixture("binanceFutures.json"), "/api/v3/coins/markets": fixture("coinsMarkets.json"),
  "/api/v3/global": fixture("coingeckoGlobal.json"),
};
const answers = new Map(Object.entries(LISTED)), asked: string[] = [];
const sockets = new Map<string, FakeSocket>();
class FakeSocket {
  static OPEN = 1;
  readyState = 1;
  onopen?: () => void; onmessage?: (event: { data: string }) => void; onclose?: (event: { code: number }) => void;
  constructor(url: string) { sockets.set(new URL(url).hostname, this); setImmediate(() => this.onopen?.()); }
  send() {}
}

const port = await new Promise<number>((resolve) => {
  const probe = createServer().listen(0, "127.0.0.1", () => { const { port } = probe.address() as AddressInfo; probe.close(() => resolve(port)); });
});
mock.timers.enable({ apis: ["setTimeout", "setInterval", "Date"], now: Date.UTC(2027, 0, 1) });
Object.assign(globalThis, {
  WebSocket: FakeSocket,
  // Gate is never reached: no answer of its is listed.
  fetch: async (url: string) => {
    const path = new URL(url).pathname;
    asked.push(path);
    return answers.has(path) ? Response.json(answers.get(path)) : new Response("", { status: 503 });
  },
});
process.argv.push(`--port=${port}`);
await import("./main.ts");
after(() => setImmediate(() => process.exit()));  // the service runs for ever; the exit code is the test's

const settled = async () => { for (let i = 0; i < 20; i++) await new Promise((resolve) => setImmediate(resolve)); };
async function pass(ms: number, step = 5000) { for (let t = 0; t < ms; t += step) { mock.timers.tick(step); await settled(); } }
const read = <T,>(path: string) => new Promise<T>((resolve, reject) => {
  get({ port, host: "127.0.0.1", path: `/api/overview/${path}` }, (response) => {
    let body = "";
    response.on("data", (chunk) => (body += chunk)).on("end", () => resolve(JSON.parse(body) as T));
  }).on("error", reject);
});
const venues = async () => (await read<CoinDetail>("coin?symbol=BTCUSDT")).venues.map((v) => v.venue);
const push = (host: string, message: unknown) => sockets.get(host)!.onmessage!({ data: JSON.stringify(message) });
const okxPush = (ts: number) => ({ data: [{ instId: "BTC-USDT-SWAP", details: [{ side: "sell", posSide: "long", sz: "1", bkPx: "100000", ts: String(ts) }] }] });

test("one source's refusal, unreadable push or silence costs only its own newer values", async () => {
  // Without a coin id yet, the whole market is read all the same.
  const ids = "/api/v3/derivatives/exchanges/binance_futures";
  answers.set(ids, {});
  await pass(5 * MINUTE);
  assert.equal(asked.filter((path) => path === "/api/v3/global").length, 1);
  assert.ok((await read<Snapshot>("snapshot")).global.marketCap! > 1e12);
  answers.set(ids, LISTED[ids]);
  await pass(5 * MINUTE);
  const before = await read<Snapshot>("snapshot");
  assert.ok(before.global.marketCap! > 1e12);
  assert.deepEqual(await venues(), ["Binance", "Bybit", "OKX", "Bitget"]);

  // #6959: a 200 that holds a refusal, or nothing, keeps the last values and shows as the source's error.
  answers.set("/v5/market/tickers", { retCode: 10006, retMsg: "Too many visits!", result: {} });
  answers.set("/api/v5/public/open-interest", { code: "50011", msg: "Too Many Requests", data: [] });
  answers.set("/api/v2/mix/market/tickers", { code: "00000", msg: "success", data: [] });
  answers.set("/api/v3/global", {});
  const binance = ["/fapi/v1/ticker/24hr", "/fapi/v1/premiumIndex"], klines = "/fapi/v1/klines";
  answers.set(klines, []);
  for (const path of binance) answers.set(path, []);
  await pass(15 * MINUTE);
  const refused = await read<Snapshot>("snapshot");
  assert.deepEqual(await venues(), ["Binance", "Bybit", "OKX", "Bitget"]);
  assert.equal(refused.global.marketCap, before.global.marketCap);
  assert.match(refused.sources.bybit!.error!, /10006 Too many visits!/);
  assert.match(refused.sources.okx!.error!, /50011/);
  assert.match(refused.sources.bitget!.error!, /no reading/);
  assert.match(refused.sources.global!.error!, /no reading/);
  assert.equal(refused.coins.length, before.coins.length);
  assert.equal(refused.coins[0]!.funding, before.coins[0]!.funding);
  assert.match(refused.sources.quotes!.error!, /no reading/);
  assert.match(refused.sources.moves!.error!, /no reading/);
  for (const path of ["/v5/market/tickers", "/api/v5/public/open-interest", "/api/v2/mix/market/tickers", ...binance]) answers.set(path, LISTED[path]);

  // #6960: a push that cannot be read is its source's error until the next one, never the end of the service.
  push("stream.bybit.com", { topic: "allLiquidation.BTCUSDT", data: [null] });
  await settled();
  assert.ok((await read<Snapshot>("snapshot")).sources["liquidations.bybit"]!.error);
  push("stream.bybit.com", fixture("bybitAllLiquidation.json"));
  await settled();
  assert.equal((await read<Snapshot>("snapshot")).sources["liquidations.bybit"]!.error, null);

  // #6986: with Gate never reached, OKX's recent liquidations are still read each hour.
  for (const hour of [1, 2]) {
    push("ws.okx.com", okxPush(Date.now()));
    const from = asked.length;
    await pass(60 * MINUTE);
    assert.ok(asked.slice(from).includes("/api/v5/public/liquidation-orders"), `hour ${hour}`);
  }
  // #6966: an exchange whose contract details have never come is asked for them each round, the others once an hour; one
  // whose details stop coming keeps its tickers going with the ones it has.
  answers.delete("/api/v2/mix/market/contracts");
  const from = asked.length;
  await pass(60 * MINUTE);
  const count = (path: string) => asked.slice(from).filter((p) => p === path).length;
  assert.ok(count("/api/v4/futures/usdt/contracts") > 6);
  assert.ok(count("/api/v2/mix/market/contracts") <= 2);
  assert.ok(count("/api/v2/mix/market/tickers") >= 10);

  // #6959: a day later the categories are read again; one answered with no coins keeps those it had.
  const sectors = async () => (await read<Snapshot>("snapshot")).coins.map((c) => c.sector);
  const split = await sectors();
  assert.ok(!split.includes("Other"), "the categories moved the untagged coin to a sector");
  answers.set("/api/v3/coins/markets", []);
  await pass(26 * 60 * MINUTE, MINUTE);
  assert.deepEqual(await sectors(), split);
});
