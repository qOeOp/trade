// The market import's status-bar line (model/marketImport.ts), read from the status `market follow` writes:
// the worst condition is named, in the order the healthcheck would fail, and skipped months are not one.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createContext } from "node:vm";
import { namespace } from "./load.mjs";

const { position, rows, summary } = await namespace("model/marketImport.ts", { sources: [], packages: [] });

const AT = "2026-11-02T00:30:00+00:00";
const caught = { state: "caught_up", rows: 0, commits: [] };
const status = (kinds = {}, extra = {}) => ({
  at: AT, next_round: "2026-11-03T00:30:00+00:00", round_refusal: null,
  kinds: {
    bars: { scope: { ...caught, through: "2026-11-01" } },
    klines: { "15m": { ...caught, missing_from: null }, ...kinds.klines },
    metrics: { BTCUSDT: { ...caught, missing_from: null, missing_days: 0 }, ...kinds.metrics },
    trades: { BTCUSDT: { ...caught, next_month: "2026-11", skipped: [] }, ETHUSDT: { ...caught, next_month: "2026-11", skipped: [] }, ...kinds.trades },
    ...(kinds.kline_flow && { kline_flow: kinds.kline_flow }),
    ...(kinds.metrics_history && { metrics_history: kinds.metrics_history }),
    ...(kinds.premium_index && { premium_index: kinds.premium_index }),
  },
  ...extra,
});
const line = (s, { stale = false, read = "2026-11-02T01:00:00+00:00" } = {}) => summary({ read_at: read, stale, status: s });

test("a healthy service is caught up, and a round running says so", () => {
  assert.deepEqual(line(status()), { text: "Market: caught up", tone: null, running: false });
  assert.equal(line(status({}, { running_since: AT })).running, true);
  assert.deepEqual(line({ at: AT, running_since: AT }), { text: "Market: first round", tone: null, running: true });
  const skipped = status({ trades: { SOLUSDT: { ...caught, next_month: "2026-11", skipped: ["2025-07"] } } });
  assert.equal(line(skipped).text, "Market: caught up", "a skipped month is not a failure");
});

test("the worst condition is named first", () => {
  const waiting = { trades: { BTCUSDT: { state: "waiting", next_month: "2026-10" } } };
  assert.deepEqual(line(status(waiting)), { text: "Market: waiting trades 2026-10 (archive not out)", tone: null, running: false });
  const lagging = { trades: { ...waiting.trades, ETHUSDT: { state: "lagging", next_month: "2026-09" } } };
  assert.deepEqual(line(status(lagging)), { text: "Market: lagging trades 2026-09", tone: "misses", running: false });
  const klines = { ...lagging, klines: { "15m": { state: "lagging", missing_from: "2026-08-05", left: 2 } } };
  assert.equal(line(status(klines)).text, "Market: lagging trades 2026-09", "a month of trades is named before a day of klines");
  const filling = status({ kline_flow: { "*": { state: "waiting", left: 9 } }, klines: { "15m": { state: "waiting", missing_from: "2026-11-01", left: 1 } } });
  assert.equal(line(filling).text, "Market: waiting klines from 2026-11-01 (archive not out)", "what is filled last is named last");
  assert.equal(line(status({ kline_flow: { "*": { state: "waiting", left: 9 } } })).text, "Market: filling kline_flow");
  assert.equal(line(status({ metrics_history: { "*": { state: "waiting", left: 9 } } })).text, "Market: filling metrics_history");
  assert.equal(line(status({ premium_index: { "*": { state: "waiting", left: 9 } } })).text, "Market: filling premium_index");
  const unknown = Object.fromEntries(Object.entries(status().kinds).map(([k, e]) => [k, Object.fromEntries(Object.keys(e).map((c) => [c, { state: "unknown" }]))]));
  assert.deepEqual(line({ ...status(), kinds: unknown, round_refusal: { code: "MARKET_UNREACHABLE" } }).text, "Market: unknown — MARKET_UNREACHABLE");
  const stopped = { ...lagging, metrics: { SOLUSDT: { state: "stopped", refusal: { code: "NO_HISTORY" } } },
                    trades: { ...lagging.trades, SOLUSDT: { state: "stopped", refusal: { code: "SCHEMA_MISMATCH" } } } };
  assert.deepEqual(line(status(stopped)), { text: "Market: stopped — NO_HISTORY +1", tone: "fail", running: false });
  assert.deepEqual(line(status(stopped), { stale: true, read: "2026-11-03T07:45:00+00:00" }).text, "Market: no round for 31 h");
});

test("the table lists bars, klines, metrics and trades, each contract in order", () => {
  assert.deepEqual(rows(status()).map((r) => `${r.kind}/${r.contract}`),
    ["bars/scope", "klines/15m", "metrics/BTCUSDT", "trades/BTCUSDT", "trades/ETHUSDT"]);
});

test("bars name the last day they hold: the status's through is an exclusive end", () => {
  assert.equal(position({ state: "caught_up", through: "2026-11-01" }), "through 2026-10-31");
  assert.equal(position({ state: "caught_up", through: "2026-01-01" }), "through 2025-12-31");
  assert.equal(line(status({}, { kinds: { bars: { scope: { state: "lagging", through: "2026-10-28" } } } })).text, "Market: lagging bars through 2026-10-27");
});

/** state/marketImport.ts after the page's server answers each of `replies` in turn: an HTTP status, or "none" when
 *  the page's own server does not answer. */
async function importState(replies) {
  const atom = (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; };
  const context = createContext({
    window: { setTimeout: () => 0, clearTimeout: () => {} },
    document: { hidden: false, addEventListener: () => {}, removeEventListener: () => {} },
    fetch: async () => {
      const reply = replies.shift();
      if (reply === "none") throw new TypeError("Failed to fetch");
      return { status: reply, ok: reply < 300, json: async () => (reply < 300 ? { read_at: AT, stale: false, status: { at: AT } } : null) };
    },
  });
  const m = await namespace("state/marketImport.ts", { context, sources: ["lib/transport", "lib/polled", "lib/presence"], packages: [],
    stubs: { "state/atom": { atom, useAtom: (a) => a.get() } } });
  await m.detectMarketImport();
  while (replies.length) await m.readMarketImport();
  const state = m.useMarketImport();
  return state.kind === "unavailable" ? [state.kind, state.error.code] : [state.kind];
}

test("a page server that does not answer leaves the service unknown until it has been seen", async () => {
  assert.deepEqual(await importState(["none"]), ["checking"]);
  assert.deepEqual(await importState([404, "none"]), ["absent"]);
  assert.deepEqual(await importState([200, "none"]), ["unavailable", "IDE_UNREACHABLE"]);
  assert.deepEqual(await importState([200]), ["ready"]);
  assert.deepEqual(await importState([500]), ["unavailable", "MARKET_IMPORT_UNREADABLE"]);
});

test("with no range set the service waits for one; an unreadable range file fails, even over a round", () => {
  const waiting = { at: AT, kinds: {}, waiting_for: "scope" };
  assert.deepEqual(line(waiting), { text: "Market: waiting for a range", tone: null, running: false });
  const refusal = { code: "USAGE_ERROR", message: "the scope file /data/market-scope is unreadable" };
  assert.deepEqual(line({ ...waiting, scope_refusal: refusal }), { text: "Market: range unreadable — USAGE_ERROR", tone: "fail", running: false });
  assert.equal(line(status({}, { scope_refusal: refusal })).text, "Market: range unreadable — USAGE_ERROR", "rounds on the last range still say so");
});
