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

test("a switch, a switch back and a lost stream ask only for what the page lacks; a journal not resumed starts over", async () => {
  const opened = [], timers = [];
  let signedOut = false;
  class EventSource {
    constructor(url) { this.url = url; this.listeners = {}; this.readyState = 1; opened.push(this); }
    addEventListener(name, f) { this.listeners[name] = f; }
    close() { this.readyState = 2; }
    send(name, data, lastEventId = "") { this.listeners[name]({ data: JSON.stringify(data), lastEventId }); }
  }
  const atom = (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; };
  const { follow, useStream } = await namespace("state/paperStream.ts", { context: createContext({ EventSource, setTimeout: (f) => timers.push(f) }), packages: [],
    stubs: { "model/paper": { CATEGORIES: [] }, "state/atom": { atom, persistedAtom: atom, useAtom: (a) => a.get() },
             "lib/transport": { signedOut: () => signedOut }, "lib/paperApi": { streamUrl: (_, symbol, at, barsAt) => `${symbol} at ${at} bars at ${barsAt}` } } });
  const bar = (symbol, t) => ({ kind: "bar", wall_ns: t, ts_event: t, instrument_id: `${symbol}-PERP.BINANCE` });
  const shown = () => { const { lines, bars, loaded, answered } = useStream(); return plain([lines.map((l) => l.wall_ns), bars.map((b) => b.ts_event), loaded, answered]); };
  follow(1, "ETHUSDT");
  opened[0].send("lines", [{ kind: "started", wall_ns: 1 }, bar("ETHUSDT", 2)], "2");
  assert.deepEqual(shown(), [[1], [2], false, false], "a page holding nothing shows each part as it comes (#4609)");
  opened[0].send("loaded", {}, "2");
  follow(1, "BTCUSDT");
  opened[1].send("resumed", true);
  opened[1].send("lines", [bar("BTCUSDT", 1)]);  // a part before the page's position names none
  assert.deepEqual(shown(), [[1], [1], true, false]);
  opened[1].onerror();
  assert.equal(useStream().link, "lost");
  assert.equal(opened[1].readyState, 2, "the browser does not open it again, with the URL it had");
  timers.shift()();
  opened[2].send("resumed", true);
  opened[2].send("lines", [bar("BTCUSDT", 1), bar("BTCUSDT", 3), { kind: "order", wall_ns: 4 }], "4");
  opened[2].send("loaded", {}, "4");
  assert.deepEqual(shown(), [[1, 4], [1, 3], true, true]);
  follow(1, "ETHUSDT");
  assert.deepEqual(shown(), [[1, 4], [2], true, false], "back: its bars show at once");
  follow(1, null);
  opened[4].send("resumed", true);
  opened[4].send("lines", []);
  opened[4].send("closes", { ETHUSDT: [[2, 1]] }, "4");
  opened[4].onerror();
  timers.shift()();
  assert.deepEqual(opened.map((e) => e.url), ["ETHUSDT at  bars at undefined", "BTCUSDT at 2 bars at undefined", "BTCUSDT at 2 bars at undefined",
    "ETHUSDT at 4 bars at 2", "null at 4 bars at undefined", "null at 4 bars at 4"]);
  opened[5].send("lines", [{ kind: "started", wall_ns: 7 }], "1");  // another journal, or a daemon that reads no position
  assert.deepEqual([shown(), plain(useStream().closes)], [[[7], [], false, false], {}]);
  opened[5].readyState = 2;  // refused, which a browser leaves closed: 502 while the daemon restarts
  opened[5].onerror();
  timers.shift()();
  assert.equal(opened[6].url, "null at 1 bars at 1", "a refused stream is asked again");
  opened[6].onerror();
  signedOut = true;
  timers.shift()();
  assert.equal(opened.length, 7, "not once the sign-in expired: every answer is refused until the page is reloaded");
  signedOut = false;
  opened[6].onerror();
  follow(2, "ETHUSDT");
  assert.deepEqual([shown(), opened[7].url], [[[], [], false, false], "ETHUSDT at  bars at undefined"], "another run");
  timers.shift()();
  assert.equal(opened.length, 8, "a run no longer followed is not asked for");
});

// The page on a daemon that sends a journal as paper/serve.py does: `resumed` when it goes on from the page's positions
// (here the count of lines), a batch's last event naming the position reached, the Account view's closes after its lines.
// The sequences append, switch the contract, cut the stream after any event, leave the page, seal the run, and hand it to
// a daemon that reads no position or to one that holds another journal. A clock of its own runs the page's timers.
test("whatever happens to its streams, the page holds the journal's lines and bars once each", async () => {
  const symbols = ["ETHUSDT", "BTCUSDT"], bar = (l) => l.kind === "bar", of = (l, symbol) => l.instrument_id.startsWith(symbol);
  let seed = 1;
  const under = (n) => (seed = (seed * 48271) % 2147483647) % n;
  for (let run = 0; run < 300; run++) {
    let journal = [], from = 0, wall = 0, sealed = false, positions = true, timers = [], symbol = null, now = null;
    const write = (n) => { for (; n > 0; n--) journal.push(under(3) ? { kind: "bar", wall_ns: ++wall, ts_event: wall, close: `${wall}`,
      instrument_id: `${symbols[under(2)]}-PERP.BINANCE` } : { kind: "order", wall_ns: ++wall }); };
    class EventSource {
      constructor(url) {
        const [view, at, barsAt] = JSON.parse(url), count = (id) => (positions && id?.startsWith(`${from}:`) ? Number(id.split(":")[1]) : 0);
        Object.assign(this, { listeners: {}, readyState: 0, id: "", view, sent: count(at), queue: [] });
        now = this;
        if (this.sent) this.queue.push(["resumed", true]);
        else if (positions && sealed && at) {  // a capture tells whose positions they are once it is read that far
          this.queue.push(["resumed", true]);
          this.batch([{ kind: "bar", wall_ns: 0, ts_event: 0, close: "0", instrument_id: `${view ?? symbols[0]}-PERP.BINANCE` }]);
          this.queue.push(["resumed", false]);
        }
        const earlier = journal.slice(count(barsAt), this.sent).filter(bar);
        while (this.sent && earlier.length) this.batch(earlier.splice(0, 1 + under(4)));
        this.rest();
        this.queue.push(["loaded", {}], ...(sealed ? [["end", { status: "complete" }]] : []));
      }
      addEventListener(name, f) { this.listeners[name] = f; }
      close() { this.readyState = 2; }
      batch(lines, id = null) {
        const closes = {};
        if (!this.view) for (const l of lines.filter(bar)) (closes[l.instrument_id.split("-")[0]] ??= []).push([l.ts_event, Number(l.close)]);
        const more = Object.keys(closes).length, name = positions ? id : null;
        this.queue.push(["lines", lines.filter((l) => (bar(l) ? this.view && of(l, this.view) : true)), more ? null : name]);
        if (more) this.queue.push(["closes", closes, name]);
      }
      rest() {
        do {
          const lines = journal.slice(this.sent, this.sent + 1 + under(5));
          this.batch(lines, `${from}:${this.sent += lines.length}`);
        } while (this.sent < journal.length);
      }
      deliver(n) {
        for (; n > 0 && this.queue.length && this.readyState !== 2; n--) {
          const [name, data, id] = this.queue.shift();
          this.id = id ?? this.id;
          this.listeners[name]({ data: JSON.stringify(data), lastEventId: this.id });
        }
      }
    }
    const atom = (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; };
    const { follow, useStream } = await namespace("state/paperStream.ts", { context: createContext({ EventSource, setTimeout: (f) => timers.push(f) }), packages: [],
      stubs: { "model/paper": { CATEGORIES: [] }, "state/atom": { atom, persistedAtom: atom, useAtom: (a) => a.get() }, "lib/paperApi": { streamUrl: (_, ...asked) => JSON.stringify(asked) } } });
    const cut = () => { if (now.readyState !== 2) now.onerror(); }, wake = () => { for (const f of timers.splice(0)) f(); };
    const steps = [
      () => { if (!sealed) { write(1 + under(6)); if (now.readyState !== 2) now.rest(); } },
      () => { symbol = [null, ...symbols][under(3)]; follow(1, symbol); },
      () => { cut(); if (under(2)) wake(); },
      () => { follow(null, null); follow(1, symbol); },
      () => { cut(); positions = !positions; wake(); },
      () => { if (!under(4)) { cut(); from = wall; journal = []; sealed = !under(2); write(under(9)); follow(null, null); follow(1, symbol); } },
      () => { if (!sealed && !under(4)) { sealed = true; now.queue.push(["end", { status: "complete" }]); } },
    ];
    write(under(12));
    follow(1, symbol);
    for (let n = 0; n < 25; n++) { steps[under(steps.length)](); now.deliver(under(8)); }
    wake();
    now.deliver(Infinity);
    const { lines, bars, closes, answered, seal } = useStream(), all = {};
    if (!symbol) for (const l of journal.filter(bar)) (all[l.instrument_id.split("-")[0]] ??= []).push([l.ts_event, Number(l.close)]);
    assert.deepEqual(plain({ lines, bars, closes, answered, sealed: !!seal }), { lines: journal.filter((l) => !bar(l)),
      bars: symbol ? journal.filter((l) => bar(l) && of(l, symbol)) : [], closes: all, answered: true, sealed }, `sequence ${run}`);
  }
});
