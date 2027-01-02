import assert from "node:assert/strict";
import { test } from "node:test";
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
