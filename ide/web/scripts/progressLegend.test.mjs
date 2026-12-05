// The progress chart's legend names a gain against the target only when the line has one (ledger/targets.py: a line
// reads its own targets, else the default, else none).
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const { Progress } = await loader({ stubs: {
  "widgets/useFolded": { useFolded: () => new Set() },
  "widgets/FoldedRuns": { FoldedRuns: () => null },
  "ui/hooks/useSize": { useSize: () => [null, { width: 0, height: 0 }] },
  "ui/hooks/useGlide": { useGlide: () => "" },
  "state/selection": { select: () => {} },
  "state/linking": { crosshair: { set() {} }, hovered: { set() {} }, hoverProps: () => ({}), requestFocus: () => {},
    useAxisView: () => ({ x0: 0, unit: 32 }), useCrosshair: () => null },
} }).namespace("widgets/Progress.tsx");

const point = (trial_id, annual_return) => ({ id: `rsi@${trial_id}`, trial_id, x: trial_id, annual_return, max_drawdown: null });
const widget = (targets) => ({ type: "progress", targets, recommended: [], axis: { scope_start: null },
  points: [point(1, 0.05), point(2, 0.3), point(3, -0.1)] });

test("with a target, gains are split into those meeting it and those below it", () => {
  const html = renderToStaticMarkup(createElement(Progress, { widget: widget({ annual_return: 0.2, max_drawdown: 0.15 }) }));
  assert.match(html, /Meets target/);
  assert.match(html, /Gain below target/);
  assert.match(html, /Loss/);
});

test("without a target, a gain is named a gain, never below a target that is not set", () => {
  const html = renderToStaticMarkup(createElement(Progress, { widget: widget(null) }));
  assert.doesNotMatch(html, /target/i);
  assert.match(html, />Gain</);
  assert.match(html, /Loss/);
});
