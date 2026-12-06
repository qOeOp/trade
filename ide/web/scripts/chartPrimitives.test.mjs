// Every series primitive on the charts takes the chart, series and redraw it is attached with, lets them go when
// detached, and draws its pane views at their layers in the pane's bitmap scope (widgets/paper/primitive.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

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
  const Primitive = (await namespace(`widgets/paper/${file}.ts`))[name];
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
