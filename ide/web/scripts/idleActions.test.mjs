// A button that would do nothing now says so: the history page's Expand all and Collapse all, and a window header's actions.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const empty = (name) => ({ [name]: () => null });
const line = (name, rows) => ({ line: name, closed: true, dev_start: "", dev_end: "", participants: rows, research_trials: 1, rows: Array.from({ length: rows }, (_, i) => (
  { source_sha256: `${name}${i}`, candidate: `${name}@${i}`, run: i, development: { kind: "development", label: "development", trade_start: "", trade_end: "" }, cells: [], control_reproduces: true, summary: null })) });

async function bar(lines) {
  const { HistoryPage } = await loader({ stubs: {
    "state/history": { useHistory: () => ({ history: { ledger_commit: "a", short_days: 300, lines }, reading: false, error: null, next: [] }) },
    "state/researchLines": { useResearchLines: () => ({ lines: [] }) },
    "widgets/history/LinePanels": { PickedBar: () => null, usePicked: () => ({}) },
    "widgets/history/LineRow": { ...empty("HeadColumns"), LineRow: ({ line: l, open }) => createElement("i", null, `${l.line} ${open}`), listColumns: () => "" },
    "widgets/history/LoadingLines": empty("LoadingLine"), "ui/Dropdown": empty("DropdownChoice"), "ui/InfoTip": empty("InfoTip"), "ui/Tip": empty("Tip"),
  } }).namespace("widgets/history/HistoryPage.tsx");
  const html = renderToStaticMarkup(createElement(HistoryPage));
  return { open: [...html.matchAll(/<i>(.*?)<\/i>/g)].map((m) => m[1]),
    off: [...html.matchAll(/<button([^>]*)>(Expand all|Collapse all)</g)].filter((m) => / disabled=""/.test(m[1])).map((m) => m[2]) };
}

test("Expand all is greyed once every line shown is open, Collapse all while none is", async () => {
  assert.deepEqual(await bar([line("a", 1), line("b", 1)]), { open: ["a true", "b false"], off: [] });
  assert.deepEqual(await bar([line("a", 1)]), { open: ["a true"], off: ["Expand all"] });
});

test("a window header's action that would do nothing is greyed, keeps its tooltip and takes no click", async () => {
  const buttons = [];
  const { PanelHeader } = await loader({ stubs: { "ui/IconButton": { IconButton: (p) => { buttons.push(p); return null; } } } }).namespace("ui/PanelHeader.tsx");
  const action = (id, useIdle) => ({ id, icon: "hide", label: id, run: () => {}, useIdle });
  renderToStaticMarkup(createElement(PanelHeader, { actions: [action("idle", () => true), action("ready", () => false), action("always")] }));
  assert.deepEqual(buttons.map((b) => [b.label, b["aria-disabled"] === true, typeof b.onClick]), [["idle", true, "undefined"], ["ready", false, "function"], ["always", false, "function"]]);
});
