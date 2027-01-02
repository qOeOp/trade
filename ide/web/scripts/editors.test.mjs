import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

// The source view's state outside React: its hooks read their atoms directly.
const atomModule = await loader().namespace("state/atom.ts");
const shell = atomModule.atom({ page: "runs", last: { left: "versions" } }), selected = [];
const { useComparing, openSource, openDiff, toggleDiff, showLineage } = await loader({ sources: ["state/editors"], stubs: {
  "state/atom": { ...atomModule, useAtom: (a) => a.get() }, "state/selection": { select: (id) => selected.push(id) }, "state/linking": { requestFocus: () => {} },
  "state/shell": { shell, showToolWindow: (id) => shell.set({ page: "research", last: { left: id } }) },
} }).namespace("state/editors.ts");

test("a version's source opens whole and selects the version, so the editor and Details show the same one", () => {
  openSource("rsi@5");
  assert.deepEqual([selected.at(-1), shell.get().last.left, useComparing()], ["rsi@5", "sources", false]);
});

test("the comparison stays on from version to version until it is turned off or the source view is left", () => {
  toggleDiff();
  openSource("rsi@4");
  assert.equal(useComparing(), true);
  toggleDiff();
  assert.equal(useComparing(), false);
  for (const leave of [showLineage, () => shell.set({ page: "runs", last: { left: "sources" } })]) {
    openDiff("rsi@3");
    assert.deepEqual([selected.at(-1), useComparing()], ["rsi@3", true], "Details' Diff opens the comparison");
    leave();
    openSource("rsi@3");
    assert.equal(useComparing(), false);
  }
});

test("a run of a version the drawn line does not hold opens no source: the page has none, and selecting it would lose the run", async () => {
  const known = (id) => id === "rsi@3", item = ({ label, disabled }) => React.createElement("i", null, `${label}${disabled ? " off" : ""}`);
  const { RunMenu } = await loader({ stubs: {
    "state/selection": { isKnown: known }, "state/editors": { locate() {}, openSource() {} }, "state/phone": { usePhone: () => false },
    "state/paperRunActions": { resumePaper() {} },
    "state/paper": Object.fromEntries(["activeRun", "deleteDialog", "deleting", "startDialog", "startPaper", "stopDialog", "resuming", "useLifecycleBusy", "useListingAt",
      "useStartBlocked", "useStartClosed", "useStarting", "useStopping"].map((name) => [name, () => null])),
    "ui/ActionGroup": { ActionButton: () => null }, "icons/Icon": { Icon: () => null },
    "ui/ContextMenu": { Menu: ({ items }) => items, MenuItem: item, MenuSeparator: () => null },
  } }).namespace("widgets/runs/RunTile.tsx");
  const { Exceptions } = await loader({ stubs: {
    react: { ...React, useState: () => [new Set([0]), () => {}] }, "state/selection": { isKnown: known }, "state/editors": { openSource() {} }, "icons/Icon": { Icon: () => null },
  } }).namespace("widgets/paper/Exceptions.tsx");
  const failure = { instrument_id: "", callback: "on_bar", exception: "ValueError", count: 1, message: "m", traceback: "t" };
  for (const [candidate, offered] of [["rsi@3", true], ["other@1", false], [null, false]]) {
    const menu = renderToStaticMarkup(React.createElement(RunMenu, { run: { candidate, state: "sealed", id: 1 } }, null));
    assert.equal(menu.includes("<i>Open source</i>"), offered, menu);
    assert.equal(renderToStaticMarkup(React.createElement(Exceptions, { failures: [failure], sealed: true, only: null, candidate })).includes("Open the source"), offered);
  }
});
