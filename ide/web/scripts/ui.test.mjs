// Shared ui/ parts: a region that crashed, popovers, and the keys rows and tables take.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createContext } from "node:vm";
import * as React from "react";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { drawn, walk } from "./harness.mjs";
import { loader } from "./load.mjs";

// One region whose render throws says so in its own place, with a Retry, and draws again when it shows something
// else (#4291). Server rendering skips error boundaries, so the boundary's two steps are called directly.
{
  const { Crashed } = await loader({ sources: ["ui/Crashed", "ui/TextButton"] }).namespace("ui/Crashed.tsx");
  const failed = (props) => {
    const boundary = new Crashed(props);
    boundary.state = { ...boundary.state, ...Crashed.getDerivedStateFromError(new TypeError("x is undefined")) };
    return renderToStaticMarkup(boundary.render());
  };

  test("a region keeps its error while it shows the same thing, and draws again when one part of what it shows changes", () => {
    const view = {}, state = { error: new Error("e"), stack: "", reset: [view, "v@1", 3] };
    assert.equal(Crashed.getDerivedStateFromProps({ reset: [view, "v@1", 3] }, state), null);
    assert.deepEqual(Crashed.getDerivedStateFromProps({ reset: [view, "v@1", 4] }, state), { error: null, stack: "", reset: [view, "v@1", 4] });
    assert.equal(Crashed.getDerivedStateFromProps({ reset: [{}, "v@1", 3] }, state)?.error, null, "a new view draws it again");
  });

  test("a named region shows its name, the error and a Retry, not the page's crash screen", () => {
    const html = failed({ name: "Details", reset: null, children: null });
    assert.match(html, /Details stopped drawing/);
    assert.match(html, /TypeError: x is undefined/);
    assert.match(html, />Retry</);
    assert.doesNotMatch(html, /Reload the page/);
    assert.match(failed({ reset: null, children: null }), /Reload the page/, "the root keeps its crash screen");
  });
}

// PopoverWidget serves a toolbar widget (a panel below it that its children can close) and a status bar item (its
// detail above it, read again each time it opens).
{
  let open = false;
  const react = { ...React, useState: () => [open, (v) => { open = v; }] };
  const part = (type) => (props) => ({ type, props });
  const Popover = { Root: part("Root"), Trigger: part("Trigger"), Portal: part("Portal"), Content: part("Content") };
  const { PopoverWidget } = await loader({ stubs: { react, "radix-ui": { DropdownMenu: {}, Popover }, "icons/Icon": { Icon: () => null } } })
    .namespace("ui/Dropdown.tsx");
  const content = (root) => root.props.children[1].props.children;

  test("a toolbar widget opens its panel below, and its children can close it", () => {
    open = true;
    const panel = content(PopoverWidget({ label: "Runs", trigger: "T", children: (close) => ({ close }) }));
    assert.equal(panel.props.side, undefined);
    assert.equal(panel.props.align, "start");
    panel.props.children.close();
    assert.equal(open, false);
  });

  test("a status item opens its detail above, reading it each time it opens", () => {
    open = false;
    let reads = 0;
    const root = PopoverWidget({ status: true, label: "Sync", trigger: "T", onOpen: () => reads++, children: "detail" });
    root.props.onOpenChange(true);
    root.props.onOpenChange(false);
    assert.equal(reads, 1);
    const detail = content(root);
    assert.deepEqual([detail.props.side, detail.props.align, detail.props.children], ["top", "end", "detail"]);
    assert.match(detail.props.className, /\[&_tbody_tr:last-child_td\]:border-b-0/);
  });
}

// Tabs and Segmented rows move their choice and focus with the arrow keys (ui/Tabs.tsx, ui/Segmented.tsx).
{
  const graph = loader({ stubs: { "ui/Tip": { Tip: ({ children }) => children } } });
  const { Tabs } = await graph.namespace("ui/Tabs.tsx");
  const { Segmented } = await graph.namespace("ui/Segmented.tsx");

  // Renders a row and returns its markup and a key press on it: `at` is the option the key is pressed on; the press
  // returns what was chosen and which option took focus. A key the row takes stops there, so a list around it (the
  // Runs menu moves its rows on the same keys) does not act on it too.
  function row(Row, props) {
    let tree;
    const html = renderToStaticMarkup(createElement(() => (tree = Row(props))));
    const group = walk(tree).find((el) => el.props?.onKeyDown);
    const press = (key, at) => {
      const focused = [];
      const options = props.items.map((_, i) => ({ focus: () => focused.push(i) }));
      let prevented = false, stopped = false;
      group.props.onKeyDown({ key, target: options[at], currentTarget: { querySelectorAll: () => options },
        preventDefault: () => { prevented = true; }, stopPropagation: () => { stopped = true; } });
      assert.equal(stopped, prevented, "a key the row takes goes no further, and one it leaves reaches the page");
      return { chosen: picked.splice(0), focused, prevented };
    };
    return { html, press };
  }
  const picked = [];
  const onChange = (id) => picked.push(id);
  const stops = (html, role) => [...html.matchAll(new RegExp(`role="${role}"[^>]*tabindex="(-?\\d)"|tabindex="(-?\\d)"[^>]*role="${role}"`, "g"))].map((m) => m[1] ?? m[2]);

  test("tabs are one Tab stop at the open tab; the arrow keys open and focus the next, wrapping and passing a disabled one", () => {
    const items = [{ id: "a", label: "A" }, { id: "b", label: "B", disabled: true }, { id: "c", label: "C" }];
    const { html, press } = row(Tabs, { items, value: "a", onChange, label: "Views" });
    assert.deepEqual(stops(html, "tab"), ["0", "-1", "-1"]);
    assert.deepEqual(press("ArrowRight", 0), { chosen: ["c"], focused: [2], prevented: true });
    assert.deepEqual(press("ArrowRight", 2), { chosen: ["a"], focused: [0], prevented: true });
    assert.deepEqual(press("ArrowLeft", 0), { chosen: ["c"], focused: [2], prevented: true });
    assert.deepEqual(press("End", 0), { chosen: ["c"], focused: [2], prevented: true });
    assert.deepEqual(press("Home", 2), { chosen: ["a"], focused: [0], prevented: true });
    assert.deepEqual(press("Enter", 0), { chosen: [], focused: [], prevented: false });
  });

  test("a key pressed off the tabs, on a control held beside the open one, moves nothing", () => {
    const items = [{ id: "a", label: "A" }, { id: "b", label: "B" }];
    const { press } = row(Tabs, { items, value: "a", onChange, label: "Views" });
    assert.deepEqual(press("ArrowRight", 5), { chosen: [], focused: [], prevented: false });
  });

  test("with no tab open, the first that can open is the Tab stop", () => {
    const items = [{ id: "a", label: "A", disabled: true }, { id: "b", label: "B" }];
    const { html } = row(Tabs, { items, value: null, onChange, label: "Views" });
    assert.deepEqual(stops(html, "tab"), ["-1", "0"]);
  });

  test("a radio group is one Tab stop at its choice; the arrow keys in either axis move the choice", () => {
    const items = [{ id: "x", label: "X" }, { id: "y", label: "Y" }, { id: "z", label: "Z" }];
    const { html, press } = row(Segmented, { items, value: "y", onChange, label: "Side" });
    assert.deepEqual(stops(html, "radio"), ["-1", "0", "-1"]);
    assert.deepEqual(press("ArrowDown", 1), { chosen: ["z"], focused: [2], prevented: true });
    assert.deepEqual(press("ArrowUp", 1), { chosen: ["x"], focused: [0], prevented: true });
    assert.deepEqual(press("ArrowLeft", 0), { chosen: ["z"], focused: [2], prevented: true });
  });
}

// ↑ ↓ in a popup's list move the focus one row, through whatever the list is nested in (ui/roving.ts).
{
  const document = { activeElement: null };
  const through = ({ children }) => children ?? null, nothing = () => null;
  const runs = ["a@1", "b@1", "c@1", "d@1"].map((candidate, i) => ({ paper_id: i + 1, candidate, state: "running", symbols: ["BTCUSDT-PERP"] }));
  const graph = loader({ context: createContext({ document }), stubs: {
    "radix-ui": { Popover: { Root: through, Trigger: through, Portal: through, Content: "div" } },
    "icons/Icon": { Icon: nothing }, "ui/CoinLogo": { CoinName: ({ coin }) => coin }, "ui/hooks/useNow": { useNow: () => 0 },
    "widgets/live/DemoBadge": { DemoBadge: nothing }, "widgets/paper/PaperHistory": { PaperHistory: nothing }, "widgets/paper/Exceptions": { exceptionsText: nothing, raised: nothing },
    "widgets/runs/RunTile": { Ended: nothing, health: () => ({ tone: "meets", late: false }) },
    "widgets/runs/RunRow": { RunRow: ({ run }) => createElement("div", { role: "option" }, run.candidate) },
    "state/liveTrading": { useLiveTrading: () => ({ view: { runs: [] }, places: [], read: true }) }, "state/machines": { useMachines: () => [] }, "state/liveWorkspace": { openLiveLaunch: nothing, showLiveRun: nothing },
    "state/paper": { usePaperRuns: () => ({ runs }), usePaperService: () => "present" }, "state/paperStream": { tradesTab: {} },
    "state/researchLines": { useResearchLines: () => ({ lines: [] }) }, "state/selection": { isKnown: () => true },
    "state/shown": { useShown: () => ({ run: null, liveRun: null, stage: "paper" }) }, "state/stage": { chooseRun: nothing }, "state/timeZone": { useTimeZone: () => "UTC" },
  } });
  const { RunMenuList } = await graph.namespace("widgets/runs/RunMenuList.tsx"), { CoinMenu } = await graph.namespace("ui/CoinMenu.tsx");

  /** The page elements `node` draws, its components called, each knowing the elements `around` it, innermost first. */
  const drawn = (node, around = []) => {
    if (!node || typeof node !== "object") return [];
    if (Array.isArray(node)) return node.flatMap((one) => drawn(one, around));
    if (typeof node.type === "function") return drawn(node.type(node.props), around);
    if (typeof node.type !== "string") return drawn(node.props.children, around);
    const el = { props: node.props, around, focus: () => { document.activeElement = el; } };
    return [el, ...drawn(node.props.children, [el, ...around])];
  };
  /** Draws `element`, its search box focused, and returns that box, its rows and a key press on the focused element: it rises to
   *  each element around it, as in the page, and answers which row then has the focus and whether the key was taken. */
  function popup(element, list, row) {
    let page;
    renderToStaticMarkup(createElement(() => { page = drawn(element); return null; }));
    for (const el of page) el.querySelectorAll = (selector) => { assert.equal(selector, row.selector); return page.filter((one) => one.around.includes(el) && row.is(one)); };
    const around = page.find(list), rows = page.filter((el) => el.around.includes(around) && row.is(el));
    const press = (key) => {
      let prevented = false, stopped = false;
      const target = document.activeElement;
      for (const el of [target, ...target.around]) if (!stopped)
        el.props.onKeyDown?.({ key, target, currentTarget: el, preventDefault: () => { prevented = true; }, stopPropagation: () => { stopped = true; } });
      return [rows.indexOf(document.activeElement), prevented];
    };
    const box = page.find((el) => el.props.autoFocus);
    box.focus();
    return { box, rows, press };
  }
  const steps = ({ box, rows, press }, count) => {
    assert.equal(rows.length, count);
    assert.deepEqual(press("a"), [-1, false], "a letter is the search box's");
    for (const at of [...rows.keys(), count - 1]) assert.deepEqual(press("ArrowDown"), [at, true]);
    for (const at of [...rows.keys()].reverse().slice(1).concat(0)) assert.deepEqual(press("ArrowUp"), [at, true]);
    box.focus();
    assert.deepEqual(press("ArrowUp"), [0, true], "from the search box either key goes to the first");
  };

  test("↑ ↓ in the Runs menu move one run at a time, from the search box to the first and no further than the ends", () =>
    steps(popup(createElement(RunMenuList, { close: nothing }), (el) => "data-run-menu" in el.props,
      { selector: "[role=option]", is: (el) => el.props.role === "option" }), runs.length));

  test("↑ ↓ in the coin menu move one coin at a time, across its groups", () => {
    const coins = (...symbols) => symbols.map((symbol) => ({ symbol, side: null }));
    const groups = [{ title: "Traded", coins: coins("A", "B", "C") }, { title: "Not traded", coins: coins("D", "E", "F", "G") }];  // past six, a box to find one
    steps(popup(createElement(CoinMenu, { groups, coin: null, onPick: nothing }), (el) => el.props.onKeyDown,
      { selector: "[data-coin]", is: (el) => "data-coin" in el.props }), 7);
  });
}

// DataTable (ui/DataTable.tsx): sortable headers are buttons, and a row takes the keys that open it.
{
  const { DataTable, columns } = await loader({ stubs: {
    "icons/Icon": { Icon: () => null },
    "state/linking": { hoverProps: () => ({}) },
  } }).namespace("ui/DataTable.tsx");

  const col = columns();
  const cols = [col.accessor("name", { header: "Name" }), col.accessor("venue", { header: "Venue", enableSorting: false })];
  const data = [{ id: "a", name: "alpha", venue: "x" }, { id: "b", name: "beta", venue: "y" }];

  // Renders the table through a wrapper that keeps the element tree DataTable returns, so its handlers can be called.
  function render(props) {
    let tree;
    const Probe = () => (tree = DataTable(props));
    const html = renderToStaticMarkup(createElement(Probe));
    return { html, tree };
  }

  test("a sortable header is a button and says its order; a header that does not sort is neither", () => {
    const { html } = render({ data, columns: cols, rowId: (r) => r.id, initialSort: [{ id: "name", desc: false }] });
    const [name, venue] = html.match(/<th[^>]*>[\s\S]*?<\/th>/g);
    assert.match(name, /aria-sort="ascending"/);
    assert.match(name, /<button type="button"/);
    assert.doesNotMatch(venue, /aria-sort|<button/);
  });

  test("a clickable row takes focus and opens on Enter or Space, but not on a key pressed inside it", () => {
    const opened = [];
    const { html, tree } = render({ data, columns: cols, rowId: (r) => r.id, onRow: (r) => opened.push(r.id) });
    assert.equal(html.match(/<tr tabindex="0"/g)?.length, 2);
    const row = walk(tree).find((el) => el.type === "tr" && el.props.onKeyDown);
    const key = (k, inside = false) => {
      const self = {};
      row.props.onKeyDown({ key: k, currentTarget: self, target: inside ? {} : self, preventDefault() {} });
    };
    key("Enter"); key(" "); key("a"); key("Enter", true);
    assert.deepEqual(opened, ["a", "a"]);
  });

  test("a table without onRow leaves its rows out of the tab order", () => {
    const { html } = render({ data, columns: cols, rowId: (r) => r.id });
    assert.doesNotMatch(html, /<tr tabindex/);
  });
}

// A tooltip on a plain element is reached by the keyboard, as InfoTip's is; a control or chart mark keeps its own keys.
{
  const { Tooltip } = await import("radix-ui");
  const { Tip, InsideFocusable } = await loader({ stubs: { "icons/marks": { TipArrow: () => null } } }).namespace("ui/Tip.tsx");
  const shown = (child) => renderToStaticMarkup(createElement(Tooltip.Provider, null, createElement(Tip, { content: "why" }, child)));

  test("a tip's plain trigger takes focus; a control, a chart mark, a hidden span or one inside a focusable row is left as it is", () => {
    assert.match(shown(createElement("span", null, "3 late")), /<span[^>]*tabindex="0"/);
    assert.doesNotMatch(shown(createElement("button", { type: "button" }, "Go")), /tabindex/);
    assert.doesNotMatch(shown(createElement("g", null)), /tabindex/);
    assert.match(shown(createElement("span", { tabIndex: -1 }, "x")), /tabindex="-1"/);
    assert.doesNotMatch(shown(createElement("span", { "aria-hidden": true }, "x")), /tabindex/, "a screen reader skips it");
    const inRow = renderToStaticMarkup(createElement(Tooltip.Provider, null, createElement(InsideFocusable.Provider, { value: true },
      createElement(Tip, { content: "why" }, createElement("span", null, "x")))));
    assert.doesNotMatch(inRow, /tabindex/, "a focusable row's tips add no tab stops inside it");
  });
}

// A page over the IDE (ui/PanelDialog.tsx) is open as its caller says: About stays mounted while closed, and reads only
// when it opens.
test("About is open while its caller says so, asks to be closed, and is closed before Connect DoltHub opens", async () => {
  let reads = 0, closed = 0;
  const pages = [], about = { version: "1", build: "abcdef1", ledger: { running: true, remote: null } };
  const { AboutDialog } = await loader({ stubs: { react: { ...React, useEffect: (f) => f() },
    "state/about": { readAbout: () => { reads += 1; }, copyFault() {}, useAbout: () => ({ kind: "ready", about }), usePaperHealth() {}, usePublicCopy() {}, useReleaseBehind() {} },
    "state/market": { useOverviewService() {} }, "state/marketImport": { useMarketImport() {} }, "state/ledgerPages": { openLedgerPage: (page) => pages.push([page, closed]) },
    "state/paper": { usePaperService() {} }, "icons/Icon": { Icon: () => null } } }).namespace("widgets/About.tsx");
  const dialog = (open) => drawn(AboutDialog({ open, onClose: () => { closed += 1; } }));
  assert.deepEqual([dialog(false).props.open, reads], [false, 0]);
  const root = dialog(true);
  assert.deepEqual([root.props.open, reads], [true, 1]);
  root.props.onOpenChange(false);
  assert.equal(closed, 1);
  const body = (node) => !node || typeof node !== "object" ? [] : Array.isArray(node) ? node.flatMap(body)
    : [node, ...body(/^(AboutBody|Ledger|Row)$/.test(node.type?.name ?? "") ? node.type(node.props) : node.props?.children)];
  body(root).find((node) => node.props?.children === "Connect DoltHub").props.onClick();
  assert.deepEqual(pages, [["dolthub", 2]]);
});
