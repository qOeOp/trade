// The backtest's daily bars (state/backtestBars.ts): a failed read is asked again when its chart is shown again,
// and only then.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const b = { window: [Date.UTC(2024, 0, 1), Date.UTC(2024, 0, 3)] }, market = "2024-02-01";
const failed = { kind: "absent", message: "TypeError: Failed to fetch" }, refused = { kind: "refused", code: "MARKET", message: "no" };
const bars = { kind: "bars", candles: [{ time: 1704067200, close: 2 }] };

/** The module with React's dependency rule: `draw` runs a component's hooks, whose effects and memos run anew only as
 *  what they depend on changes; `show` is a chart just shown. */
async function page(answers) {
  const asked = [];
  let slots, at;
  const slot = (deps, run) => {
    const i = at++, last = slots[i];
    if (!last || deps.some((d, k) => !Object.is(d, last.deps[k]))) slots[i] = { deps, value: run() };
    return slots[i].value;
  };
  const { namespace } = loader({ packages: [], stubs: {
    react: { useMemo: (f, deps) => slot(deps, f), useEffect: (f, deps) => { slot(deps, f); }, useSyncExternalStore: (subscribe, get) => get() },
    "lib/barsApi": { fetchBars: async (symbol) => { asked.push(symbol); return answers[symbol].shift(); } },
    "lib/storage": { readJson: (_, v) => v, writeJson() {} },
  } });
  const hooks = await namespace("state/backtestBars.ts");
  const show = (use) => {
    const own = [];
    // Drawn again many times, as each answer put in the atom draws a chart again.
    return async () => {
      let value;
      for (let n = 0; n < 5; n++) {
        slots = own; at = 0; value = use(hooks);
        await new Promise((done) => setImmediate(done));
      }
      return value;
    };
  };
  return { asked, show };
}

for (const [name, answer] of [["failed", failed], ["refused", refused]]) {
  test(`a contract's ${name} read is asked once while shown, and again when shown again`, async () => {
    const p = await page({ BTCUSDT: [answer, answer, bars] }), use = (h) => h.useBacktestBars("BTCUSDT", b, market);
    const draw = p.show(use);
    assert.deepEqual(await draw(), answer);
    assert.deepEqual(await draw(), answer);
    assert.equal(p.asked.length, 1);
    assert.deepEqual(await p.show(use)(), answer);
    assert.equal(p.asked.length, 2);
    assert.equal((await p.show(use)()).kind, "ready");
    assert.equal((await p.show(use)()).kind, "ready");
    assert.equal(p.asked.length, 3);
  });
}

test("a buy and hold asks again only the contracts whose read failed", async () => {
  const p = await page({ BTCUSDT: [bars], ETHUSDT: [failed, bars] });
  const use = (h) => h.useBuyAndHold(["BTCUSDT", "ETHUSDT"], b, market);
  assert.deepEqual(await p.show(use)(), { closes: null, note: "Backtest bars · TypeError: Failed to fetch" });
  assert.deepEqual(p.asked, ["BTCUSDT", "ETHUSDT"]);
  assert.deepEqual(await p.show(use)(), { closes: { BTCUSDT: [[1704067200, 2]], ETHUSDT: [[1704067200, 2]] }, note: null });
  assert.deepEqual(p.asked, ["BTCUSDT", "ETHUSDT", "ETHUSDT"]);
});

test("a pool's buy and hold sends at most two reads at a time, and drops the ones not sent once no chart shows it (#4195)", async () => {
  const held = [], asked = [];
  let cleanup = null;
  const { namespace } = loader({ packages: [], stubs: {
    react: { useMemo: (f) => f(), useEffect: (f) => { cleanup = f(); }, useSyncExternalStore: (_, get) => get() },
    "lib/barsApi": { fetchBars: (symbol) => { asked.push(symbol); return new Promise((done) => held.push(() => done(bars))); } },
  } });
  const hooks = await namespace("state/backtestBars.ts");
  const symbols = Array.from({ length: 50 }, (_, i) => `C${i}USDT`);
  hooks.useBuyAndHold(symbols, b, market);
  assert.deepEqual(asked, ["C0USDT", "C1USDT"]);
  held.shift()();
  await new Promise((done) => setImmediate(done));
  assert.deepEqual(asked, ["C0USDT", "C1USDT", "C2USDT"], "the next waiting read goes as one ends");
  cleanup();
  for (const release of held.splice(0)) release();
  await new Promise((done) => setImmediate(done));
  assert.equal(asked.length, 3, "a read not sent before the chart closed is never sent");
  hooks.useBuyAndHold(symbols.slice(0, 4), b, market);
  assert.deepEqual(asked.slice(3), ["C3USDT"], "shown again, the dropped ones are asked anew; the read ones stay read");
});

test("a read waiting for both the contract chart and the buy and hold stays when only the buy and hold closes", async () => {
  const held = [], asked = [], cleanups = [];
  const { namespace } = loader({ packages: [], stubs: {
    react: { useMemo: (f) => f(), useEffect: (f) => { cleanups.push(f()); }, useSyncExternalStore: (_, get) => get() },
    "lib/barsApi": { fetchBars: (symbol) => { asked.push(symbol); return new Promise((done) => held.push(() => done(bars))); } },
  } });
  const hooks = await namespace("state/backtestBars.ts");
  hooks.useBuyAndHold(["AUSDT", "BUSDT", "CUSDT"], b, market);
  hooks.useBacktestBars("CUSDT", b, market);
  cleanups[0]();
  for (const release of held.splice(0)) release();
  await new Promise((done) => setImmediate(done));
  assert.deepEqual(asked, ["AUSDT", "BUSDT", "CUSDT"]);
  held.shift()();
  await new Promise((done) => setImmediate(done));
  assert.equal(hooks.useBacktestBars("CUSDT", b, market).kind, "ready");
});
