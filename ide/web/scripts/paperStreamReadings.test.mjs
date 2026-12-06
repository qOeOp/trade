// The followed run's readings (state/paperStream.ts): a stream sends its equity path once and then only the points
// from `equity_from` on (paper/serve.py equity_tail), so a run days long is not sent whole every minute.
import assert from "node:assert/strict";
import { createContext } from "node:vm";
import { test } from "node:test";
import { namespace } from "./load.mjs";

const plain = (value) => JSON.parse(JSON.stringify(value));  // out of the module's realm

test("a readings event keeps the path the page holds before equity_from and takes the rest", async () => {
  const opened = [];
  class EventSource {
    constructor(url) { this.url = url; this.listeners = {}; opened.push(this); }
    addEventListener(name, f) { this.listeners[name] = f; }
    close() {}
    send(name, data) { this.listeners[name]({ data: JSON.stringify(data) }); }
  }
  const atom = (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; };
  const { follow, useStream } = await namespace("state/paperStream.ts", { context: createContext({ EventSource }), packages: [],
    stubs: { "model/paper": { CATEGORIES: [] }, "state/atom": { atom, persistedAtom: atom, useAtom: (a) => a.get() }, "lib/paperApi": { streamUrl: () => "/stream" } } });
  follow(1, null);
  const events = opened[0];
  events.send("readings", { fills: 0, equity: [[1, 100], [2, 101]], equity_from: 0 });
  assert.deepEqual(plain(useStream().readings), { fills: 0, equity: [[1, 100], [2, 101]] });
  events.send("readings", { fills: 1, equity: [[3, 102]], equity_from: 2 });
  assert.deepEqual(plain(useStream().readings), { fills: 1, equity: [[1, 100], [2, 101], [3, 102]] });
  events.send("readings", { fills: 1, equity: [[3, 99], [4, 98]], equity_from: 2 });  // a late funding settlement
  assert.deepEqual(plain(useStream().readings.equity), [[1, 100], [2, 101], [3, 99], [4, 98]]);
  events.send("readings", { fills: 1, equity: [[1, 100]], equity_from: 0 });  // a reconnect sends it whole again
  assert.deepEqual(plain(useStream().readings.equity), [[1, 100]]);
});

test("a live frame keeps the lines it adds nothing to, and the bars likewise", async () => {
  const opened = [];
  class EventSource {
    constructor(url) { this.url = url; this.listeners = {}; opened.push(this); }
    addEventListener(name, f) { this.listeners[name] = f; }
    close() {}
    send(name, data) { this.listeners[name]({ data: JSON.stringify(data) }); }
  }
  const atom = (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; };
  const { follow, useStream } = await namespace("state/paperStream.ts", { context: createContext({ EventSource }), packages: [],
    stubs: { "model/paper": { CATEGORIES: [] }, "state/atom": { atom, persistedAtom: atom, useAtom: (a) => a.get() }, "lib/paperApi": { streamUrl: () => "/stream" } } });
  follow(1, "BTCUSDT");
  const events = opened[0];
  const bar = (t) => ({ kind: "bar", wall_ns: t, ts_event: t, instrument_id: "BTCUSDT-PERP.BINANCE" });
  events.send("lines", [{ kind: "started", wall_ns: 1 }, bar(2)]);
  const first = useStream();
  events.send("lines", [bar(3)]);  // a minute's bar: nothing for the lines
  const second = useStream();
  assert.equal(second.lines, first.lines);
  assert.equal(second.bars.length, 2);
  events.send("lines", [{ kind: "socket", wall_ns: 4, state: "up" }]);  // no bar
  const third = useStream();
  assert.equal(third.bars, second.bars);
  assert.equal(third.lines.length, 2);
});

test("a contract switch's resumed first batch in parts adds each part to the lines the page holds", async () => {
  // paper/serve.py sends a resumed stream's first batch a read at a time (#4659): `resumed`, `lines` parts, `loaded`.
  const opened = [];
  class EventSource {
    constructor(url) { this.url = url; this.listeners = {}; opened.push(this); }
    addEventListener(name, f) { this.listeners[name] = f; }
    close() {}
    send(name, data) { this.listeners[name]({ data: JSON.stringify(data) }); }
  }
  const atom = (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; };
  const { follow, useStream } = await namespace("state/paperStream.ts", { context: createContext({ EventSource }), packages: [],
    stubs: { "model/paper": { CATEGORIES: [] }, "state/atom": { atom, persistedAtom: atom, useAtom: (a) => a.get() }, "lib/paperApi": { streamUrl: () => "/stream" } } });
  const bar = (symbol, t) => ({ kind: "bar", wall_ns: t, ts_event: t, instrument_id: `${symbol}-PERP.BINANCE` });
  follow(1, "BTCUSDT");
  opened[0].send("lines", [{ kind: "started", wall_ns: 1 }, bar("BTCUSDT", 2), { kind: "socket", wall_ns: 3, state: "up" }]);
  opened[0].send("loaded", {});
  follow(1, "ETHUSDT");
  const events = opened[1];
  events.send("resumed", { lines: 2, bars: 0 });
  events.send("lines", [bar("ETHUSDT", 2)]);
  assert.equal(useStream().loaded, true, "the run's lines were loaded before the switch");
  events.send("lines", [bar("ETHUSDT", 4), { kind: "socket", wall_ns: 5, state: "down" }]);
  events.send("lines", []);
  events.send("loaded", {});
  assert.deepEqual(plain(useStream().bars.map((b) => b.ts_event)), [2, 4]);
  assert.deepEqual(plain(useStream().lines.map((l) => l.wall_ns)), [1, 3, 5]);
});
