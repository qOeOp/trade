// The desktop's "Delete run?" names only the copies that keep a deleted Paper run: `paper delete` removes it from the
// Paper database, whose Dolt history and backup keep it; the Paper database never reaches the research ledger or its
// public DoltHub copy (ledger/service.py publishes only the research ledger).
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement, Fragment } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const part = ({ children }) => createElement(Fragment, null, children);
const parts = { Root: part, Portal: part, Overlay: () => null, Content: part, Title: part, Description: part, Close: part, Cancel: part, Action: part };

test("deleting a sealed run names the Paper database, its history and backup, not the ledger or a public copy", async () => {
  const doomed = { paper_id: 41, candidate: "rsi@3", state: "sealed" };
  const { PaperDialogs } = await loader({ stubs: {
    "radix-ui": { Dialog: parts, AlertDialog: parts },
    "state/atom": { useAtom: (a) => a.value },
    "state/paper": { startDialog: { value: null }, stopDialog: { value: null }, deleteDialog: { value: doomed },
      usePaperRuns: () => ({ runs: [doomed], running: 0, memory: null, starting: [] }),
      deletePaper() {}, startDefaults() {}, startPaper() {}, stopPaper() {} },
    "icons/Icon": { Icon: () => null },
  } }).namespace("widgets/paper/PaperDialogs.tsx");
  const html = renderToStaticMarkup(createElement(PaperDialogs));
  const said = html.slice(html.indexOf("Delete run?")).replace(/\s+/g, " ");
  assert.match(said, /Paper database/);
  assert.match(said, /backup/);
  assert.doesNotMatch(said, /DoltHub|public|ledger/i);
});
