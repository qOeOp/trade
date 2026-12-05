// The Paper toolbar's RunHealth shows missing bars and protection gaps as separate counts, never one under the other's name.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const empty = () => null;
const graph = loader({ stubs: {
  "state/timeZone": { useTimeZone: () => "UTC" },
  "ui/hooks/useNow": { useNow: () => 0 },
  "widgets/runs/RunTile": { Ended: empty, health: () => ({ tone: "meets", text: "Paper running", late: false }) },
  "widgets/runs/RunRow": { RunRow: empty },
  "widgets/paper/PaperHistory": { PaperHistory: empty },
  "widgets/paper/Exceptions": { exceptionsText: () => "", raised: () => 0 },
  "ui/TextButton": { TextButton: empty },
  "state/researchLines": { useResearchLines: () => ({ lines: [] }) },
  "state/selection": { isKnown: () => true },
  "state/paperStream": { tradesTab: { set: empty } },
} });
const { RunHealth } = await graph.namespace("widgets/paper/RunPicker.tsx");
const render = (missing_bars, protection_gaps) => {
  const run = { paper_id: 1, candidate: "c@1", state: "running", readings: { missing_bars, protection_gaps, exceptions: 0, last_bar_ns: null, started_ns: null } };
  return renderToStaticMarkup(createElement(RunHealth, { run, chain: [run], now: 0, failures: null }));
};

test("both kinds of gap show, each with its own count", () => {
  const html = render(2, 3);
  assert.match(html, /2 missing bars/);
  assert.match(html, /3 protection gaps/);
  assert.doesNotMatch(html, />5 /);
});

test("one kind alone shows only that kind", () => {
  assert.match(render(0, 3), /3 protection gaps/);
  assert.doesNotMatch(render(0, 3), /missing bar/);
  assert.match(render(2, 0), /2 missing bars/);
  assert.doesNotMatch(render(2, 0), /protection gap/);
});
