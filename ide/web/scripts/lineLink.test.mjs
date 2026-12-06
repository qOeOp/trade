import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

// A `?line=` link followed from outside the IDE while browser storage holds another page (History, Market, Runs)
// shows the research view, so the named line, or its refusal (LINE_UNKNOWN), is on the page rather than the page
// last left (#4254). A reload, a history step or the IDE's own line switch keeps the page the reader left.
const refusal = "Unknown research line: missing-line";
const origin = "http://127.0.0.1:8000";
const editor = async (search, page, { type = "navigate", referrer = "" } = {}) => {
  const storage = new Map([["rg-shell@5", JSON.stringify({
    page, split: false,
    open: { left: null, right: "inspector", split: null, bottom: null },
    last: { left: "versions", right: "inspector", split: "agent", bottom: "progress" },
    size: { left: 400, right: 420, split: 360, bottom: 260 },
  })]]);
  globalThis.window = {
    location: { search, origin }, localStorage: { getItem: (k) => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v) },
    performance: { getEntriesByType: (kind) => kind === "navigation" ? [{ type }] : [] }, document: { referrer },
  };
  const page_ = (name) => () => React.createElement("div", null, name);
  const { namespace, loaded } = loader({ stubs: {
    react: { ...React, useSyncExternalStore: (_subscribe, get) => get() },
    "model/view": { useView: () => ({ line: { name: "" }, widgets: [] }), useWidget: () => undefined },
    "state/update": { viewStatus: { get: () => ({ text: refusal, busy: false }), subscribe: () => () => {} } },
    "state/editors": { useOpenFile: () => ({ id: null, diff: false, pinned: false }) },
    "state/stage": { chooseStage() {} },
    "state/market": { useMarketView: () => ({ path: [], coin: null }), useSnapshot: () => null },
    "state/shown": { useShown: () => ({ version: null, stage: null, run: null, trial: null }) },
    "widgets/registry": { RENDERERS: { lineage: { Component: page_("LINEAGE") } } },
    "widgets/history/HistoryPage": { HistoryPage: page_("HISTORY_PAGE") },
    "widgets/market/MarketPage": { MarketPage: page_("MARKET_PAGE") },
    "widgets/paper/RunsPage": { RunsPage: page_("RUNS_PAGE") },
    "widgets/source/SourceView": { SourceBar: () => null, SourceBody: () => null },
    "shell/Island": { Island: ({ children }) => React.createElement("section", null, children) },
    "ui/Waiting": { Waiting: ({ text }) => React.createElement("p", null, text) },
  } });
  const { Editor } = await namespace("shell/Editor.tsx");
  return { html: renderToStaticMarkup(React.createElement(Editor)), page: loaded("state/shell.ts").shell.get().page };
};

for (const page of ["history", "market", "runs"]) {
  test(`#4254: ?line= over a stored ${page} page shows the line's refusal`, async () => {
    const { html, page: shown } = await editor("?line=missing-line", page);
    assert.equal(shown, "research");
    assert.ok(html.includes(refusal), html);
  });
}

test("#4254: a link from another site counts as followed from outside", async () => {
  assert.equal((await editor("?line=missing-line", "market", { referrer: "https://t.me/" })).page, "research");
});

for (const [why, search, how] of [
  ["without ?line=", "", {}],
  ["on a reload", "?line=line-a", { type: "reload" }],
  ["on a history step", "?line=line-a", { type: "back_forward" }],
  ["on the IDE's own line switch", "?line=line-a", { referrer: `${origin}/?line=line-b` }],
]) {
  test(`#4254: the stored page stays ${why}`, async () => {
    const { html, page } = await editor(search, "history", how);
    assert.equal(page, "history");
    assert.ok(html.includes("HISTORY_PAGE") && !html.includes(refusal), html);
  });
}
