// The history page's Expand all and Collapse all are greyed while they would do nothing.
import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const { createElement } = React;
const empty = (name) => ({ [name]: () => null });
const line = (name, rows) => ({ line: name, closed: true, dev_start: "", dev_end: "", participants: rows, research_trials: 1, rows: Array.from({ length: rows }, (_, i) => (
  { source_sha256: `${name}${i}`, candidate: `${name}@${i}`, run: i, development: { kind: "development", label: "development", trade_start: "", trade_end: "" }, cells: [], control_reproduces: true, summary: null })) });

/** `opened`: the lines the user left open; without it the page as it first shows. */
async function bar(lines, opened) {
  const { HistoryPage } = await loader({ stubs: {
    react: { ...React, useState: (initial) => React.useState(initial === null && opened ? new Set(opened) : initial) },
    "state/history": { useHistory: () => ({ history: { ledger_commit: "a", short_days: 300, lines }, reading: false, error: null, next: [] }) },
    "state/researchLines": { useResearchLines: () => ({ lines: [] }) },
    "widgets/history/LinePanels": { PickedBar: () => null, usePicked: () => ({}) },
    "widgets/history/LineRow": { ...empty("HeadColumns"), LineRow: ({ line: l, open }) => createElement("i", null, `${l.line} ${open}`), listColumns: () => "" },
    "widgets/history/LoadingLines": empty("LoadingLine"), "ui/Dropdown": empty("DropdownChoice"), "ui/InfoTip": empty("InfoTip"), "ui/Tip": empty("Tip"),
  } }).namespace("widgets/history/HistoryPage.tsx");
  const html = renderToStaticMarkup(createElement(HistoryPage));
  return { open: [...html.matchAll(/<i>(.*?)<\/i>/g)].map((m) => m[1]),
    off: [...html.matchAll(/<button([^>]*)>(Expand all|Collapse all)</g)].filter((m) => / aria-disabled="true"/.test(m[1])).map((m) => m[2]) };
}

test("Expand all is greyed once every line shown is open, Collapse all while none is", async () => {
  assert.deepEqual(await bar([line("a", 1), line("b", 1)]), { open: ["a true", "b false"], off: [] });
  assert.deepEqual(await bar([line("a", 1)]), { open: ["a true"], off: ["Expand all"] });
  assert.deepEqual(await bar([line("a", 1), line("b", 1)], []), { open: ["a false", "b false"], off: ["Collapse all"] });
});
