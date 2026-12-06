// A chained Paper run's chart when another of its contracts is picked (#4654): the run's lines and readings carry over
// while the contract's own stream is asked for (state/paperStream.ts follow), and a long journal's resumed first batch
// comes only once the daemon has read it whole. Until it comes the chart reads the contract's bars; it never says the
// run is waiting for its first bar. Driven through state/runData.ts with the real stream, chain and stretch code.
import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createContext } from "node:vm";
import { test } from "node:test";
import { loader, namespace } from "./load.mjs";

const T0 = 1_796_294_459_937_879_763, MIN = 60_000_000_000;
const symbols = ["APEUSDT", "CYBERUSDT"], created = (ns) => new Date(ns / 1e6).toISOString().replace("T", " ").slice(0, 19);
// Run 1 refused at once and wrote no equity; run 2 continues it and has run for hours.
const run1 = { paper_id: 1, candidate: "pool@20", state: "sealed", status: "complete", symbols, created_at: created(T0 - MIN),
  seal: { started_ns: T0, stopped_ns: T0 + 7 * MIN, final_equity_usdt: null, total_return: null } };
const run2 = { paper_id: 2, candidate: "pool@20", state: "running", status: null, symbols, created_at: created(T0 + 200 * MIN),
  readings: { started_ns: T0 + 201 * MIN, starting_balance_usdt: "100000", final_equity_usdt: "99505", total_return: -0.005 } };
const readings = (equity) => ({ fills: 0, orders_submitted: 0, positions_closed: 0, missing_bars: 0, late_bars: 0, protection_gaps: 0,
  bars: equity.length, exceptions: 0, last_bar_ns: equity.at(-1)?.[0] ?? null, started_ns: equity[0]?.[0] ?? null,
  starting_balance_usdt: "100000", final_equity_usdt: equity.length ? String(equity.at(-1)[1]) : null, funding_usdt: "0", equity });
const bars = (symbol) => Array.from({ length: 60 }, (_, k) => ({ kind: "bar", wall_ns: T0 + (202 + k) * MIN, ts_event: T0 + (202 + k) * MIN,
  instrument_id: `${symbol}-PERP.BINANCE`, open: "1", high: "1", low: "1", close: "1", volume: "1" }));
const others = [{ kind: "started", wall_ns: T0 + 201 * MIN, symbols }, { kind: "snapshot", wall_ns: T0 + 263 * MIN }];
const held = { positions: [{ instrument_id: "CYBERUSDT-PERP.BINANCE", signed_qty: "1", unrealized_pnl: "0" }], orders: [] };
const sealedRun1 = [["lines", [{ kind: "started", wall_ns: T0, symbols }]], ["loaded", {}], ["failures", []],
  ["readings", { ...readings([]), started_ns: T0, equity_from: 0 }], ["end", { started_ns: T0, stopped_ns: T0 + 7 * MIN, stop_reason: "REFUSED", final_equity_usdt: null, reasons: [] }]];
// A going run's stream whole: its first batch in parts, then `loaded`, its state and readings.
const whole = (symbol) => [["lines", others.slice(0, 1)], ["lines", [...bars(symbol), others[1]]], ["loaded", {}], ["state", held], ["failures", []],
  ["readings", { ...readings([[T0 + 201 * MIN, 100_000], [T0 + 262 * MIN, 99_505]]), equity_from: 0 }]];

// React's memo and effect semantics, enough for one hook-only component rendered again and again.
function hooks() {
  const slots = [], pending = [];
  let i = 0;
  const same = (a, b) => a && b && a.length === b.length && a.every((x, k) => Object.is(x, b[k]));
  return {
    react: {
      useMemo: (f, deps) => { const s = slots[i++]; if (s && same(s.deps, deps)) return s.value; slots[i - 1] = { deps, value: f() }; return slots[i - 1].value; },
      useEffect: (f, deps) => { const k = i++, s = slots[k]; if (!(s && same(s.deps, deps))) pending.push(() => { s?.cleanup?.(); slots[k] = { deps, cleanup: f() }; }); },
    },
    render(f) {
      for (let pass = 0; pass < 10; pass++) { i = 0; const out = f(); if (!pending.length) return out; while (pending.length) pending.shift()(); }
      throw new Error("the effects never settle");
    },
  };
}

async function page() {
  const opened = [];
  class EventSource {
    constructor(url) { this.url = url; this.listeners = {}; this.closed = false; opened.push(this); }
    addEventListener(name, f) { this.listeners[name] = f; }
    close() { this.closed = true; }
    send(name, data) { if (!this.closed) this.listeners[name]?.({ data: JSON.stringify(data) }); }
  }
  const atom = (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; };
  const tab = atom("APEUSDT"), h = hooks(), shown = { run: run2, chain: [run1, run2], stage: "paper", version: "pool@20" }, listing = { runs: [run1, run2] };
  const { namespace: load } = loader({ context: createContext({ EventSource, URLSearchParams }), stubs: {
    react: h.react,
    "state/atom": { atom, persistedAtom: atom, useAtom: (a) => a.get() },
    "state/shown": { useShown: () => shown },
    "state/stage": { paperTab: tab },
    "state/backtest": { useBacktest: () => null },
    "state/compare": { followComparison() {} },
    "state/paper": { usePaperRuns: () => listing },
  } });
  const { useRunDriver, useRunData } = await load("state/runData.ts");
  const drive = () => h.render(() => { useRunDriver(); return useRunData(); });
  // Each stream the page opened and has not been answered yet gets `events` as the daemon sends them.
  const answer = (pick, events) => { for (const e of opened.filter((e) => !e.closed && !e.answered && pick(e.url))) {
    e.answered = true; e.onopen?.(); for (const [name, data] of structuredClone(events)) { e.send(name, data); drive(); } } };
  return { drive, answer, tab };
}

const empty = () => null;
async function chart(data) {
  const { ChartCard } = await namespace("widgets/paper/ChartCard.tsx", { stubs: {
    "state/atom": { useAtom: () => "trades" }, "state/compare": { useComparison: () => null }, "state/paperStream": { tradesTab: {} },
    "state/backtest": { backtestNote: () => null }, "state/backtestBars": { barsNote: () => null, useBacktestBars: () => null, useBuyAndHold: () => ({ closes: null, note: null }) },
    "ui/Missing": { ChartSkeleton: ({ note }) => createElement("p", null, note) }, "ui/TextButton": { TextButton: empty },
    "widgets/paper/CandleChart": { CandleChart: ({ symbol, bars: drawn }) => createElement("p", null, `${drawn.length} ${symbol} bars drawn`) },
    "widgets/paper/EquityChart": { EquityChart: empty }, "widgets/paper/backtestCandles": { leadOf: () => null },
    "widgets/paper/equityStretches": { continuous: () => null, stretchName: () => "" }, "widgets/paper/ChartSwitches": { ChartSwitches: empty }, "widgets/paper/Observation": { Observation: empty },
  } });
  return renderToStaticMarkup(createElement(ChartCard, { version: "pool@20", run: run2, view: data.view, s: data.s, a: data.a, fills: data.fills,
    stretches: data.stretches, targets: { limit: null, annual: null }, trial: null, backtest: null, testing: false, paper: null }));
}

test("#4654: another contract of a chained run reads its bars until its stream answers, then draws them", async () => {
  const { drive, answer, tab } = await page();
  drive();
  answer((url) => url.includes("runs/1/"), sealedRun1);
  answer((url) => url.includes("runs/2/"), whole("APEUSDT"));
  assert.match(await chart(drive()), /60 APEUSDT bars drawn/);
  tab.set("CYBERUSDT");
  drive();
  answer((url) => url.includes("runs/1/"), sealedRun1);  // the earlier run's stream of the contract: sealed, read at once
  const asked = drive();
  assert.equal(asked.s.symbol, "CYBERUSDT");
  assert.ok(asked.s.readings && asked.s.lines.some((l) => l.kind === "restart"), "the run's readings carry over and its chain is joined");
  const said = await chart(asked);
  assert.doesNotMatch(said, /bars drawn/, "no empty candle chart (\"Waiting for the first CYBERUSDT bar\") while its bars are read");
  assert.match(said, /Reading the CYBERUSDT bars/);
  // The daemon answers the resumed stream once it has read the journal whole: what came since, the contract's bars, loaded.
  answer((url) => url.includes("runs/2/stream?symbol=CYBERUSDT&lines="), [["resumed", { lines: 2, bars: 0 }], ["lines", bars("CYBERUSDT")], ["loaded", {}], ["state", held]]);
  assert.match(await chart(drive()), /60 CYBERUSDT bars drawn/);
});

test("#4654: a contract whose stream answered with no bar of it says it waits for its first bar", async () => {
  const { drive, answer } = await page();
  drive();
  answer((url) => url.includes("runs/1/"), sealedRun1);
  answer((url) => url.includes("runs/2/"), whole("BTCUSDT"));  // the run has bars, none of APEUSDT
  assert.match(await chart(drive()), /0 APEUSDT bars drawn/);
});
