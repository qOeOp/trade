// #6605, the IDE's items: a paper run's fall from its peak and an unknown equity on the phone, the repository a first
// start takes, the versions the release host's palette offers, and a sector tile's foot.
import assert from "node:assert/strict";
import * as React from "react";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { find, hooks, runServices, walk } from "./harness.mjs";
import { loader } from "./load.mjs";

const none = () => null, flat = (html) => html.split(/<[^>]+>/).join("");

async function phonePage(stream) {
  let facts;
  const run = { paper_id: 1, symbols: ["BTCUSDT"], state: "running", candidate: null, config: {}, seal: null,
    readings: { starting_balance_usdt: "10000", final_equity_usdt: "9900", total_return: -0.01, max_drawdown: 0.1, started_ns: 0, outline: [[0, 10000], [2e9, 9900]] } };
  const { namespace } = loader({ stubs: {
    "state/paper": { useListingAt: () => ({ runs: [run] }), usePaperService: () => "present", ...runServices(() => "present") },
    "state/machines": { machines: null, awayText: none }, "state/atom": { useAtom: none }, "state/researchLines": { useResearchLines: () => ({ lines: [] }) },
    "state/timeZone": { useTimeZone: () => "UTC" }, "state/paperStream": { follow() {}, useStream: () => stream }, "state/phone": { closeRun() {}, usePhone: () => true },
    "ui/hooks/useNow": { useNow: () => 3000 }, "shell/phone/PhoneTop": { PhoneTop: none }, "icons/Icon": { Icon: none },
    "ui/PhoneBar": { PhonePage: ({ children }) => createElement("div", null, children) }, "widgets/runs/RunTile": { health: () => ({ text: "", tone: "pass" }) },
    "widgets/detail/ReadingsBoard": { Board: ({ f }) => { facts = f; return null; } }, "widgets/phone/EquityLine": { EquityLine: none },
    "shell/phone/RunCards": { clock: () => "", keep: (t) => t, since: () => "", Version: none },
  } });
  const { PaperPage } = await namespace("shell/phone/PaperPage.tsx");
  renderToStaticMarkup(createElement(PaperPage, { id: "1" }));
  return facts.account;
}

test("the phone measures the fall from the peak on the run's whole path, not on its outline", async () => {
  const stream = { key: "1", lines: [], readings: { equity: [[0, 10000], [1e9, 11000], [2e9, 9900]] }, seal: null, loaded: true };
  assert.ok(Math.abs((await phonePage(stream)).dd - 0.1) < 1e-9);
  const unread = await phonePage({ ...stream, readings: null, loaded: false });
  assert.deepEqual([unread.dd, unread.stale], [null, true], "being read, not a figure from the outline");
});

test("an unknown amount has no unit", async () => {
  const { namespace } = loader({ stubs: { "icons/Icon": { Icon: none } } });
  const { Amount } = await namespace("ui/PhoneParts.tsx"), { MISSING } = await namespace("lib/format.ts");
  const shown = (value) => flat(renderToStaticMarkup(createElement(Amount, { value })));
  assert.equal(shown(null), MISSING);
  assert.equal(shown(9986.91), "9,986.91USDT");
});

test("a first start takes the repositories the service takes (ledger/first_run.py origin_of)", async () => {
  const { namespace } = loader({ stubs: {} });
  const { namesRepository } = await namespace("lib/setupApi.ts");
  for (const text of ["owner/repo", " owner/repo/ ", "https://www.dolthub.com/repositories/owner/repo", "dolthub.com/repositories/owner/repo/data/main?x=1", "https://doltremoteapi.dolthub.com/owner/repo"]) assert.ok(namesRepository(text), text);
  for (const text of ["https://github.com/owner/repo", "https://www.dolthub.com/owner/repo", "a/b/c", "owner/", "my repo/x y", ""]) assert.ok(!namesRepository(text), text);
});

test("the release host's palette offers its open lines' versions, the recommended one first", async () => {
  const items = [], done = [], atom = (v) => ({ get: () => v, set: (n) => { v = n; } });
  const tag = (name) => (props) => { if (name === "Item") items.push(props); return createElement(React.Fragment, null, props.heading, props.children); };
  const { namespace } = loader({ stubs: {
    cmdk: { Command: Object.fromEntries(["Dialog", "Input", "List", "Empty", "Group", "Item"].map((n) => [n, tag(n)])) },
    "state/atom": { atom, useAtom: (a) => a.get() }, "state/shell": { paletteOpen: atom(true), showRunsPage: () => done.push("runs") },
    "state/navigate": { showVersion: () => done.push("graph"), showCoin() {} }, "state/market": { useSnapshot: none },
    "state/selection": { useSelection: none, select: (id) => done.push(id) },
    "state/researchLines": { useResearchLines: () => ({ lines: [{ name: "old", closed: true, candidates: ["x@1"] }, { name: "trend", closed: false, candidates: ["t@1", "t@2", "t@3"] }] }) },
    "state/researchReadings": { useLineReadings: () => ({ lines: { trend: { recommended: "t@2" } } }) },
    "state/machines": { machinesDialog: atom(null), useMachines: () => [] },
    "state/paper": { isStopping: () => false, startDialog: atom(null), starting: atom(new Map()), stopDialog: atom(null), stopping: atom(new Set()), usePaperRuns: none, usePaperService: () => "present" },
    "lib/plane": { executionPlane: () => true }, "icons/Icon": { Icon: none }, "icons/marks": { RoleMark: none }, "state/testing": { useGates: none },
    "widgets/PredictionMark": { PredictionMark: none }, "widgets/ReadingBadge": { ReadingBadge: none }, "shell/returnFocus": { returnFocus: none },
  } });
  const { CommandPalette } = await namespace("shell/CommandPalette.tsx");
  const html = flat(renderToStaticMarkup(createElement(CommandPalette, { actions: [] })));
  assert.match(html, /Run paper….*3 versions not running.*Versions · 3/);
  const versions = items.filter((i) => /^t@/.test(i.value ?? ""));
  assert.deepEqual(versions.map((i) => i.value), ["t@2 trend", "t@3 trend", "t@1 trend"]);
  versions[0].onSelect();
  assert.deepEqual(done, ["t@2", "runs"], "a pick does what the toolbar's does");
});

test("a sector tile's foot shows only what fits whole", async () => {
  const { namespace } = loader({ stubs: { "icons/Icon": { Icon: none }, "state/phone": { usePhone: () => false } } });
  const { HeatTile } = await namespace("ui/HeatTile.tsx");
  const data = { kind: "sector", name: "Layer 1", coins: [], cap: 1.234e12, value: 1, median: -0.0123, up: 112, down: 134 };
  let longest = 0;
  for (let width = 95; width <= 500; width += 5) {
    const html = renderToStaticMarkup(createElement(HeatTile, { tile: { data, x: 0, y: 0, width, height: 120 }, color: "funding", local: 87,
      frame: { width: 1200, height: 800, maxArea: 60_000, minArea: 2000 }, hovered: false, selected: false, onPick() {} }));
    const pad = Number(/padding:([\d.]+)/.exec(html)[1]), size = Number(/font-size:([\d.]+)/.exec(html)[1]), foot = flat(/whitespace-nowrap">([^<]*)<\/div><\/button>/.exec(html)[1]);
    assert.ok(foot.length * size * 0.62 + 2 * pad <= width || !foot.includes("·"), `${width}: ${foot}`);
    longest = Math.max(longest, foot.split("·").length);
  }
  assert.equal(longest, 4, "a wide tile shows all four");
});

test("a first start whose request is refused does not say that the key was added", async () => {
  globalThis.window ??= {};
  const { react, render } = hooks(), FormButton = none;
  const { namespace } = loader({ stubs: { react, "lib/clipboard": { copyText: none }, "ui/Typing": { Typing: none }, "ui/primitives": { External: none, Pressable: none },
    "ui/Field": { FormButton, TextField: none }, "state/atom": { useAtom: none }, "state/paper": { paperService: {} },
    "lib/transport": { signedOut: () => false, pageFetch: async () => ({ status: 400, json: async () => ({ code: "REMOTE_INVALID", message: "no" }) }) } } });
  const { FirstRun } = await namespace("widgets/FirstRun.tsx");
  const setup = { state: "waiting", repository: "owner/ledger", local: false, public_key: "ssh-ed25519 AAAA", key_refusal: null, step: null, refusal: null };
  const page = () => walk(render(FirstRun, { setup, onReady() {}, onOpen() {} }));
  page().find((el) => el.type === FormButton && el.props.children === "Set up public ledger").props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  const answers = page().find((el) => el.type?.name === "Answers");
  assert.equal(answers.props.keyAdded, false);
});

test("the desktop's notices take a row of its layout, all of them, so none covers a control; the phone's lie over it, and an expired session over a first start", async () => {
  const names = ["SessionNotice", "UnresolvedRuns", "MissingVersion", "PaperRefusal"], marks = Object.fromEntries(names.map((n) => [n, () => n]));
  const page = async (phone, first) => {
    const Shell = () => null, { namespace } = loader({ stubs: {
      "radix-ui": { Tooltip: { Provider: none } }, "widgets/FirstRun": { FirstRun: none }, "model/view": { NO_VIEW: {}, ViewProvider: none },
      "state/atom": { useAtom: () => first }, "state/firstRun": { firstRun: {} }, "state/phone": { usePhone: () => phone }, "shell/phone/PhoneShell": { PhoneShell: none },
      "shell/Shell": { Shell }, "widgets/MissingVersion": marks, "widgets/paper/PaperRefusal": marks, "widgets/SessionNotice": marks,
      "widgets/live/LiveDialogs": { LiveDialogs: none }, "widgets/ledger/LedgerPages": { LedgerPages: none }, "widgets/live/UnresolvedRuns": marks } });
    const tree = (await namespace("App.tsx")).App({ view: null });
    return { over: walk(tree).find((el) => /\bfixed\b/.test(el.props?.className ?? "")), row: phone || first ? null : find(tree, Shell).props.notices };
  };
  const shown = (node) => walk(node).map((el) => names.find((n) => marks[n] === el.type)).filter(Boolean);
  const desktop = await page(false);
  assert.deepEqual([desktop.over, shown(desktop.row)], [undefined, names]);
  assert.deepEqual(shown((await page(true)).over), ["SessionNotice", "PaperRefusal"]);
  for (const phone of [false, true]) assert.deepEqual(shown((await page(phone, { setup: {} })).over), ["SessionNotice"]);
});
