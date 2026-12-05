// The phone's Run paper sheet says why it lists no version: still reading the lines, the read failed, or no open line
// has one; a running version is shown with that reason, not offered.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

async function sheet(index, runs = []) {
  const { RunPaperSheet } = await loader({ stubs: {
    "ui/Sheet": { Sheet: ({ children }) => children },
    "icons/marks": { RoleMark: () => null }, "icons/Icon": { Icon: () => null },
    "lib/paperApi": { fixed: String, signed: String, amount: Number }, "model/chain": { ACTIVE: new Set(["running"]) },
    "shell/phone/RunCards": { Version: ({ name }) => name },
    "state/researchLines": { useResearchLines: () => index },
    "state/researchReadings": { useLineReadings: () => ({ lines: { l1: { recommended: "a@1" } } }), followReadings: () => {} },
    "state/paper": { startDialog: { set() {} }, starting: {}, usePaperRuns: () => ({ runs, starting: [] }) },
    "state/atom": { useAtom: () => new Map() },
  } }).namespace("shell/phone/RunPaperSheet.tsx");
  return renderToStaticMarkup(createElement(RunPaperSheet, { open: true, onClose: () => {} }));
}

const line = { name: "l1", closed: false, candidates: ["a@1", "a@2"] };

test("while the lines are read the sheet shows placeholder rows, not an empty list", async () => {
  const html = await sheet({ lines: [], loaded: false, error: null });
  assert.match(html, /class="skeleton /);
  assert.doesNotMatch(html, /No open research line/);
});

test("a failed read of the lines is said", async () => {
  assert.match(await sheet({ lines: [], loaded: false, error: "HTTP 502" }), /HTTP 502/);
});

test("the recommended version comes first and a running one is shown as running, not offered", async () => {
  const html = await sheet({ lines: [line], loaded: true, error: null }, [{ candidate: "a@2", state: "running" }]);
  assert.ok(html.indexOf("a@1") < html.indexOf("a@2"));
  assert.match(html, /disabled=""[^>]*>[^]*?a@2[^]*?Running/);
});
