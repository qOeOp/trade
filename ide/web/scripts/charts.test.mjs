// The charts' pure parts: spans, periods, primitives and price levels; nothing is drawn.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader, namespace } from "./load.mjs";

// A trade picked in a table: the span the chart moves to around it (spanMark's `around`). Pure: nothing is drawn.
{
  const { around } = await namespace("widgets/charts/spanMark.ts");
  const DAY = 86_400, days = Array.from({ length: 400 }, (_, i) => 1_700_006_400 + i * DAY);

  test("a trade inside one day shows twenty days either side, the day it closed in view", () => {
    const opened = days[200] + 3_600, closed = days[200] + 7_200;
    assert.deepEqual(around(days, opened, closed, 20), { from: days[180], to: days[220] });
  });

  test("a long trade shows as long again either side, cut at the first and last points", () => {
    assert.deepEqual(around(days, days[150], days[250], 20), { from: days[50], to: days[350] });
    assert.deepEqual(around(days, days[5], days[40], 20), { from: days[0], to: days[75] });
    assert.deepEqual(around(days, days[390], days[399] + 60, 20), { from: days[370], to: days[399] });
  });

  test("before the first point it starts at the first; no points, no view", () => {
    assert.deepEqual(around(days, days[0] - 5 * DAY, days[0] - DAY, 20), { from: days[0], to: days[20] });
    assert.equal(around([], 0, 1, 20), null);
  });
}

// The candle chart's period pin (widgets/charts/candleView.ts): a pinned period survives any zoom, Auto re-picks.
{
  const { periodFor, pin, pinned, settledPeriod, PERIODS, periodName } = await namespace("widgets/charts/candleView.ts");

  test("a pinned period stays after a zoom that Auto would regroup", () => {
    const range = { from: 0, to: 400 };
    // 15m candles squeezed to 1 px: Auto takes a longer period, a pin keeps an hour.
    assert.notEqual(periodFor(1, 900, range), 900);
    assert.equal(settledPeriod(null, 1, 900, range), periodFor(1, 900, range));
    assert.equal(settledPeriod(60, 1, 3600, range), 3600);
    assert.equal(settledPeriod(60, 40, 3600, range), 3600);
  });

  test("a pin is kept per chart key until Auto is chosen", () => {
    assert.equal(pinned("rsi@3/BTCUSDT"), null);
    pin("rsi@3/BTCUSDT", 60);
    assert.equal(pinned("rsi@3/BTCUSDT"), 60);
    assert.equal(pinned("rsi@3/ETHUSDT"), null);
    pin("rsi@3/BTCUSDT", null);
    assert.equal(pinned("rsi@3/BTCUSDT"), null);
  });

  test("the choices are Binance's periods by name", () => {
    assert.deepEqual(PERIODS.map((s) => periodName(s / 60)), ["1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d"]);
  });
}

// Every series primitive on the charts takes the chart, series and redraw it is attached with, lets them go when
// detached, and draws its pane views at their layers in the pane's bitmap scope (widgets/charts/primitive.ts).
{
  const { namespace } = loader();
  const none = () => null;
  /** Each primitive's module, class, constructor arguments and pane views' layers, beneath to above. */
  const PRIMITIVES = [
    ["equityLayers", "EquityLayers", [none, none, none], ["bottom", "normal"]],
    ["levels", "Levels", [], ["top"]],
    ["equityCloses", "EquityCloses", [none], ["top"]],
    ["equityFills", "EquityFills", [none], ["bottom"]],
    ["equityNotes", "EquityNotes", [none], ["normal", "top"]],
    ["eventFlags", "EventFlags", [], ["bottom", "top"]],
    ["cycleBand", "CycleBand", [() => []], ["top"]],
    ["spanMark", "SpanMark", [none], ["bottom"]],
    ["tradeMarks", "TradeMarks", [], ["bottom", "top"]],
    ["stretchCaptions", "StretchCaptions", [none], ["bottom", "top"]],
  ];

  for (const [file, name, args, layers] of PRIMITIVES) {
    const Primitive = (await namespace(`widgets/charts/${file}.ts`))[name];
    test(`${name} keeps what it is attached with until detached, and draws at its layers`, () => {
      const primitive = new Primitive(...args), chart = {}, series = {}, requestUpdate = () => {};
      primitive.attached({ chart, series, requestUpdate });
      assert.equal(primitive.chart, chart);
      assert.equal(primitive.series, series);
      assert.equal(primitive.redraw, requestUpdate);
      const views = primitive.paneViews();
      assert.deepEqual(views.map((v) => v.zOrder()), layers);
      for (const view of views) {
        let scoped = 0;
        view.renderer().draw({ useBitmapCoordinateSpace: () => { scoped += 1; } });
        assert.equal(scoped, 1, "each view draws in the bitmap scope");
      }
      primitive.detached();
      assert.deepEqual([primitive.chart, primitive.series, primitive.redraw], [null, null, null]);
    });
  }
}

// A backtest's cycles on a contract chart (widgets/charts/cycleBand.ts).
{
  const { namespace } = loader();
  const { CycleBand } = await namespace("widgets/charts/cycleBand.ts"), { MISSING } = await namespace("lib/format.ts");
  test("a cycle's band and tip give its result, an unknown one in neither result's colour, and say when it was still open", () => {
    const cycle = { long: true, opened: 0, closed: 86_400_000, fees: 1, funding: 0, type: "", open: true };
    const look = { up: "up", down: "down", unknown: "unknown", upText: "", downText: "", unknownText: "", font: "11px x" };
    const time = { width: () => 400, logicalToCoordinate: (i) => 50 + 100 * i, options: () => ({ barSpacing: 100 }) };
    const drawn = (extra) => {
      const band = new CycleBand(() => [0, 86_400]), fills = [], texts = [];
      band.attached({ chart: { timeScale: () => time, paneSize: () => ({ height: 300 }) }, series: {}, requestUpdate: () => {} });
      band.set([{ ...cycle, ...extra }], look);
      const context = { save() {}, restore() {}, measureText: () => ({ width: 5 }), fillRect() { fills.push(this.fillStyle); }, fillText(t) { texts.push(t); } };
      band.paneViews()[0].renderer().draw({ useBitmapCoordinateSpace: (f) => f({ context, bitmapSize: { width: 400, height: 300 }, horizontalPixelRatio: 1, verticalPixelRatio: 1 }) });
      const tip = band.tip(100, 295);
      return [fills, texts, tip.title, tip.rows[1].text.split(" ")[0]];
    };
    assert.deepEqual(drawn({ pnl: 4 }), [["up"], ["+4.00"], "Long · +4.00", "Open"]);
    assert.deepEqual(drawn({ pnl: -1, open: false }), [["down"], ["−1.00"], "Long · −1.00", "Closed"]);
    assert.deepEqual(drawn({ pnl: null }), [["unknown"], [MISSING], `Long · ${MISSING}`, "Open"]);
  });
}

// A contract chart's price levels stack inside the pane, clear of a live last price's countdown, and a last price off the scale is
// pinned with an arrow to it (widgets/charts/levels.ts).
{
  const { Levels } = await loader({ packages: [] }).namespace("widgets/charts/levels.ts");
  const FOOT = 300;
  const level = (price, edge) => ({ id: `l${price}`, price, color: "", parts: [], pinned: "", axis: `${price}`, tag: "", tagText: "", line: true,
    ...(edge ? { edge: { tag: "e", tagText: "e" } } : {}) });
  /** The levels on a 300 px pane where price p sits at 1000 − 10p: 70 and above is inside it. */
  function make(prices, last = null, countdown = null) {
    const levels = new Levels();
    levels.attached({ chart: { paneSize: () => ({ height: FOOT }) }, series: { priceToCoordinate: (p) => 1000 - 10 * p }, requestUpdate: () => {} });
    levels.set(prices.map((p) => level(p)), { island: "", font: "12px mono" }, last === null ? null : level(last, true));
    levels.countdown(countdown);
    return levels;
  }
  /** The levels' tags (px). */
  const tags = (prices, last = null, countdown = null) => make(prices, last, countdown).tags();
  const inside = (ys) => ys.every((y) => y >= 0 && y <= FOOT);
  const apart = (ys) => ys.slice(1).every((y, i) => y - ys[i] >= 20);

  test("several levels pinned at the foot climb back from it, with or without a last price", () => {
    for (const last of [null, 80]) {
      const ys = tags([5, 6, 7], last);
      assert.ok(inside(ys), `${ys} (last ${last})`);
      assert.ok(apart(ys), `${ys} (last ${last})`);
      if (last !== null) assert.ok(ys.includes(200), "the last price's tag stays on its price");
    }
  });

  test("several levels pinned at the top come back down past the last price's tag only as far as needed", () => {
    const ys = tags([120, 130, 140], 80);
    assert.ok(inside(ys), `${ys}`);
    assert.ok(apart(ys), `${ys}`);
    assert.ok(ys.includes(200));
  });

  test("levels inside the pane keep their place", () => {
    assert.deepEqual(tags([90, 75, 72]), [100, 250, 280]);
  });

  test("a live last price's countdown keeps the next tag below clear of it", () => {
    // The last price's tag at 200, its countdown a tag's height (17) under it, the level at 215 pushed past both.
    assert.deepEqual(tags([78.5], 80, "0:42"), [200, 217, 237]);
    assert.deepEqual(tags([78.5], 80), [200, 220], "with no countdown, only a pitch apart");
  });

  test("a last price off the scale is pinned at that edge with an arrow to it", () => {
    const text = (last) => make([], last).priceAxisViews().map((v) => v.text());
    assert.deepEqual(text(150), ["↑ 150"]);
    assert.deepEqual(text(50), ["↓ 50"]);
    assert.deepEqual(text(80), ["80"]);
    const pinned = make([], 150, "0:42");
    assert.deepEqual([pinned.tags(), pinned.priceAxisViews().map((v) => v.text())], [[8.5], ["↑ 150"]], "no countdown under a pinned last price");
  });
}
