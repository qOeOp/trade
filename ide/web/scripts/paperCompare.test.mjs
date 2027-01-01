// Paper Compare shows every divergence the comparison judges (crosscheck.rerun.divergence): an equity minute that
// differs for no known cause shows even when every order matches, as do the metrics and late longer klines it counts.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const bars = { archive: 60, live: 60, missing_bars: 0, late_bars: 0, late_aggregate_bars: 2, unknown_bars: 0, side_down_bars: 0,
  published_late_bars: 0, early_bars: 0, differing_bars: 0, missing: [], late: [], late_aggregate: [], unknown: [], side_down: [],
  published_late: [], early: [], live_only: [], differing: [] };
const metrics = { archive: 12, live: 12, missing_metrics: 3, late_metrics: 1, differing_metrics: 4, live_only_metrics: 0,
  missing: [], late: [], live_only: [], differing: [] };
const result = (unexplained) => ({ kind: "paper", window: { start: "2026-12-01T00:00:00Z", end: "2026-12-01T01:00:00Z" },
  market_day: "2026-12-01", image_ref: "img", replay: { status: "passed", problems: [] },
  summary: { run_orders: 0, run_fills: 0, replay_orders: 0, replay_fills: 0, groups: 0, same: 0, differs: 0, run_only: 0,
    replay_only: 0, consequences: 0, look_ahead_suspects: 0, equity_max_difference: unexplained ? "12.5" : null,
    equity_unexplained_minutes: unexplained, missing_metrics: 3, late_metrics: 1, differing_metrics: 4,
    missing_premium_index: 2, late_premium_index: 0, differing_premium_index: 0,
    missing_index_price: 0, late_index_price: 0, differing_index_price: 0 },
  groups: [], inputs: { BTCUSDT: { bars, metrics, premium_index: null, index_price: null, warmup: null, terms: null } },
  equity: { run: [], replay: [], differences: unexplained ? [{ minute: "2026-12-01T00:07:00Z", minute_ns: 0, run: "100012.5",
    replay: "100000", difference: "12.5", cause: "unexplained", orders: [] }] : [] } });

async function component() {
  const { namespace } = loader({ stubs: {
    "state/timeZone": { useTimeZone: () => "UTC" }, "state/paperStream": { pickTrade() {}, usePickedTrade: () => null },
    "icons/Icon": { Icon: () => null }, "ui/Tip": { Tip: ({ children }) => children },
  } });
  const { Compare } = await namespace("widgets/paper/Compare.tsx");
  return Compare;
}

const render = async (unexplained, only = null) => renderToStaticMarkup(createElement(await component(),
  { r: { key: "1", state: "done", result: result(unexplained) }, run: "1", only, digits: new Map() }));

test("a run on a remote machine is not offered the comparison on Binance REST, which only this computer's runs have", async () => {
  const Compare = await component();
  const shown = (run) => renderToStaticMarkup(createElement(Compare, { run, only: null, digits: new Map(),
    r: { key: run, state: "failed", error: { code: "COMPARE_UNCOVERED", message: "no minutes" } } }));
  assert.match(shown("2"), /Compare now on Binance REST/);
  assert.doesNotMatch(shown("tokyo/2"), /Binance REST/);
});

test("an unexplained equity minute shows with no differing order, beside the metrics and late longer klines", async () => {
  const shown = await render(1);
  assert.match(shown, /1 equity minute differs for no known cause/);
  assert.match(shown, /paper 100012\.5, replay 100000/);
  assert.match(shown, /metrics: 3 missing, 1 late, 4 unlike the archive/);
  assert.match(shown, /premium index: 2 missing, 0 late, 0 unlike the archive/);
  assert.doesNotMatch(await render(1, "BTCUSDT"), /premium index:/);  // the contract shown read none
  assert.match(shown, /2 longer klines not with the source in time/);
  assert.doesNotMatch(await render(0), /equity minute/);
});

test("a comparison refused after another run was picked leaves that run's own on the page (#6962)", async () => {
  let refuse;
  const { namespace } = loader({ packages: [], sources: ["state/compare"], stubs: {
    "state/atom": { atom: (value) => ({ get: () => value, set: (next) => { value = next; } }), useAtom: (a) => a.get() },
    "lib/transport": { ApiError: class extends Error {} },
    "lib/paperApi": { comparePath: (key) => key, paperApi: (path, init) => init ? new Promise((_, reject) => { refuse = reject; }) : Promise.resolve({ state: "done" }) },
    "lib/polled": { polled: (read, _ms, map) => { const done = read().then(map); return { read: () => done, stop() {} }; } },
  } });
  const state = await namespace("state/compare.ts"), settled = () => new Promise((resolve) => setImmediate(resolve));
  state.followComparison("1");
  await settled();
  const asked = state.compare("1");
  state.followComparison("2");
  await settled();
  refuse(new Error("409"));
  await asked;
  assert.deepEqual(state.useComparison(), { key: "2", state: "done" });
});
