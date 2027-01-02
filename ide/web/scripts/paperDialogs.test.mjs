// The Paper dialogs (widgets/paper/PaperDialogs.tsx): starting a run, said refusals, and stopping one.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement, Fragment } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { hooks, walk, NO_MACHINES } from "./harness.mjs";
import { loader, namespace } from "./load.mjs";

// "Run paper" starts once however it is asked: Cmd/Ctrl+Enter while a start is in flight is ignored as the
// disabled Start button is, so the dialog keeps saying Starting… until that start settles.
{
  const part = ({ children }) => children;
  const parts = { Root: part, Portal: part, Overlay: () => null, Content: part, Title: part, Description: part, Close: part, Cancel: part, Action: part };

  test("a second Cmd+Enter during a start sends nothing and keeps the dialog busy", async () => {
    const { react, render, seek } = hooks();
    const starts = [];
    let settle;
    const { PaperDialogs } = await namespace("widgets/paper/PaperDialogs.tsx", { stubs: {
      react,
      "radix-ui": { Dialog: parts, AlertDialog: parts },
      "state/atom": { useAtom: (a) => a.value },
      "state/phone": { phoneNow: () => false, usePhone: () => false }, "ui/Contracts": { Contracts: () => null }, "state/machines": NO_MACHINES, "lib/plane": { executionPlane: () => false },
      "state/paperRunActions": { deletePaper() {}, stopPaper() {} }, "lib/paperApi": { ...await namespace("lib/paperApi.ts"), startDefaults: () => new Promise(() => {}) },
      // As state/paper.ts answers: the in-flight candidate's second start is refused at once.
      "state/paper": { startDialog: { value: "rsi@3", set() {} }, stopDialog: { value: null }, deleteDialog: { value: null }, useStartBlocks: () => () => null, useListingAt: () => null, useLifecycleBusy: () => null, refusal: { get: () => null, set() {} },
        usePaperRuns: () => ({ runs: [], running: 0, memory: null, starting: [] }),
         useStarting: () => false,
        startPaper: (...args) => { starts.push(args); return starts.length > 1 ? Promise.resolve(false) : new Promise((resolve) => { settle = resolve; }); } },
      "icons/Icon": { Icon: () => null },
    } });
    const dialog = () => {
      const outer = walk(render(PaperDialogs)).find((node) => node.type?.name === "StartDialog");
      seek(100);  // StartDialog's own state, apart from PaperDialogs'
      return walk(outer.type(outer.props));
    };
    const content = () => dialog().find((node) => typeof node.props?.onKeyDown === "function");
    const start = () => dialog().find((node) => node.type?.name === "FormButton" && node.props.primary);
    const enter = { key: "Enter", metaKey: true, ctrlKey: false };
    dialog().find((node) => node.type?.name === "Contracts").props.edit.lists[0].onPick();
    content().props.onKeyDown(enter);
    assert.equal(start().props.children, "Starting…");
    content().props.onKeyDown(enter);
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(starts.length, 1, "the second Cmd+Enter is not a second start");
    assert.equal(start().props.children, "Starting…", "the first start is still in flight");
    assert.equal(start().props.disabled, true);
    settle(true);
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(start().props.children, "Start");
  });
}

// "Run paper" says why it cannot start inside the dialog: Start waits while the paper memory has no room or another run
// is still stopping and sealing (its start could only wait on that run's lifecycle lock and be refused), and comes back
// once the listing says otherwise; a paper refusal is shown in the modal, not over the page where the modal would cover
// it until the dialog closes.
{
  const part = ({ children }) => children;
  const parts = { Root: part, Portal: part, Overlay: () => null, Content: part, Title: part, Description: part, Close: part, Cancel: part, Action: part };
  const text = (nodes) => nodes.flatMap((n) => [n.props?.children].flat()).filter((c) => typeof c === "string").join(" ");
  const settled = () => new Promise((resolve) => setImmediate(resolve));

  async function dialog({ memory = null, startPaper = () => Promise.resolve(false), defaults = new Promise(() => {}), effects = "every" } = {}) {
    const paper = await namespace("state/paper.ts", { stubs: { "state/phone": { openRun() {}, phoneNow: () => false },
      "state/shell": { showRunsPage() {} }, "state/stage": { chooseRun() {}, pickWanted() {} }, "state/session": { sessionRequired: { set() {} } } } });
    const listing = { runs: [], running: 0, memory, starting: [] };
    const { react, render: draw, seek } = hooks({ effects });
    let refused = null;
    const refusal = { get value() { return refused; }, get: () => refused, set: (value) => { refused = value; } };
    const { PaperDialogs } = await namespace("widgets/paper/PaperDialogs.tsx", { stubs: {
      react,
      "radix-ui": { Dialog: parts, AlertDialog: parts },
      "state/atom": { useAtom: (a) => a.value },
      "state/phone": { phoneNow: () => false, usePhone: () => false }, "ui/Contracts": { Contracts: () => null }, "state/machines": NO_MACHINES, "ui/hooks/useNow": { useNow: () => 0 }, "lib/plane": { executionPlane: () => false },
      "state/paperRunActions": { deletePaper() {}, stopPaper() {} }, "lib/paperApi": { ...await namespace("lib/paperApi.ts"), startDefaults: () => defaults },
      "state/paper": { startDialog: { value: "rsi@3", set() {} }, stopDialog: { value: null }, deleteDialog: { value: null },
        useStartBlocks: (candidate) => () => paper.startBlocked(listing, candidate), useListingAt: () => listing, useLifecycleBusy: () => null, usePaperRuns: () => listing, refusal,
         useStarting: () => false,
        startPaper: (...args) => startPaper(refusal, ...args) },
      "icons/Icon": { Icon: () => null },
    } });
    const render = () => {
      const outer = walk(draw(PaperDialogs)).find((node) => node.type?.name === "StartDialog");
      seek(100);
      return walk(outer.type(outer.props));
    };
    const contracts = () => render().find((node) => node.type?.name === "Contracts").props;
    contracts().edit.lists[0].onPick();
    return { render, seek, contracts, refusal, listing, stopping: paper.stopping, start: () => render().find((node) => node.type?.name === "FormButton" && node.props.primary) };
  }

  test("Start waits while a start could only be refused, says why, and comes back by itself", async () => {
    const run = (paper_id, state, extra = {}) => ({ paper_id, candidate: "carry@39", symbols: ["BTCUSDT"], state, ...extra });
    const { render, seek, listing, stopping, start } = await dialog({ memory: { full: "running and paused runs reserve 900 of the 900 MiB paper budget; stop a run first" } });
    const waits = (said) => { assert.equal(start().props.disabled, true); const on = render().find((node) => node.type?.name === "RunOn"); seek(200); assert.match(walk(on.type(on.props)).find((node) => node.type?.name === "PlaceList").props.places[0].text, said); };
    waits(/No room for another paper run: .*stop a run first/);
    listing.memory = null;
    listing.runs = [run(7, "stopping")];
    waits(/Paper run 7 · carry@39 is stopping and sealing; Start opens once it is sealed/);
    listing.runs = [run(7, "running")];
    stopping.set(new Set(["7"]));  // asked from this page, before the listing shows it
    waits(/Paper run 7 · carry@39 is stopping and sealing/);
    stopping.set(new Set());
    listing.runs = [run(7, "ended")];
    waits(/Paper run 7 · carry@39 has ended and is being sealed or resumed/);
    // A refused recovery holds the lock only briefly each tick: it waits on the user, not Start.
    listing.runs = [run(7, "ended", { recovery: { code: "PAPER_RESUME_REFUSED", message: "no checkpoint" } })];
    assert.equal(start().props.disabled, false);
    listing.runs = [run(7, "sealed")];
    assert.equal(start().props.disabled, false, "sealed: Start is offered again without reopening the dialog");
  });

  test("a refused start is shown in the dialog with its next steps and taken off the page, and can be started again", async () => {
    const { render, start, refusal } = await dialog({ startPaper: (refusal) => {
      refusal.set({ title: "Paper run not started · rsi@3", code: "PAPER_NOT_IN_UNIVERSE", message: "XYZUSDT is not a member",
        next: ["Name only current members with --symbols, or take them all with --universe pool."] });
      return Promise.resolve(false);
    } });
    start().props.onClick();
    await settled();
    render();
    const nodes = render();
    assert.equal(refusal.get(), null, "nothing left over the page behind the modal");
    assert.match(text(nodes), /Paper run not started · rsi@3/);
    assert.match(text(nodes), /XYZUSDT is not a member/);
    assert.match(text(nodes), /PAPER_NOT_IN_UNIVERSE/);
    assert.deepEqual(nodes.find((node) => node.type?.name === "NextSteps")?.props.steps,
      ["Name only current members with --symbols, or take them all with --universe pool."]);
    assert.equal(start().props.disabled, false, "the contracts can be changed and started again");
  });

  test("a choice made before the last replay is read stays, and the start takes the pool whole or the contracts named", async () => {
    const sent = [], scope = async () => { start().props.onClick(); await settled(); return sent.pop(); };
    const { contracts, start } = await dialog({ startPaper: (_, candidate, chosen) => { sent.push(chosen); return Promise.resolve(false); },
      defaults: Promise.resolve({ symbols: ["BTCUSDT", "ETHUSDT"], pool: false, outside: [], stopped: [], account: { starting_balance_usdt: "1", leverage: "3" } }), effects: "deps" });
    await settled();
    assert.deepEqual(await scope(), { universe: "pool" }, "the pool picked while it was read");
    assert.deepEqual(contracts().edit.offered, ["BTCUSDT", "ETHUSDT"]);
    contracts().edit.lists[1].onPick();
    assert.deepEqual(await scope(), { symbols: ["BTCUSDT", "ETHUSDT"] });
    contracts().edit.onChange(["ETHUSDT"]);
    assert.deepEqual(await scope(), { symbols: ["ETHUSDT"] });
    contracts().edit.onChange([]);
    assert.equal(start().props.disabled, true, "none named, none started");
  });

  test("another paper action's refusal while the dialog is open is shown in it, under that action's title", async () => {
    const { render, refusal } = await dialog();
    refusal.set({ title: "Paper run not stopped · ema@2", code: "PAPER_FAILED", message: "the daemon did not answer" });
    render();
    const nodes = render();
    assert.equal(refusal.get(), null);
    assert.match(text(nodes), /Paper run not stopped · ema@2/);
  });
}

// The desktop's "Stop paper?" names what the run holds as its listing last says (paper/serve.py held()): each open
// position with its unrealised P&L, or that it is flat, so stopping is not a guess at what stays recorded open.
{
  const position = (id, symbol, qty, entry, mark, pnl) => ({ position_id: id, instrument_id: `${symbol}-PERP.BINANCE`, signed_qty: qty,
    avg_px_open: entry, mark, unrealized_pnl: pnl, realized_pnl: "0 USDT" });
  // As paper/serve.py lists a running run: the runner's last positions under readings.held.
  const run = (positions) => ({ paper_id: 41, candidate: "rsi@3", state: "running", readings: { held: { minute_ns: 0, orders: [], positions } } });
  // Radix's parts as plain fragments, the portal inline, so the server render shows the dialog's content.
  const part = ({ children }) => createElement(Fragment, null, children);
  const parts = { Root: part, Portal: part, Overlay: () => null, Content: part, Title: part, Description: part, Close: part, Cancel: part, Action: part };

  async function dialog(clicked, listed, doomed = null, locked = null) {
    const { namespace: page } = loader({ stubs: {
      "radix-ui": { Dialog: parts, AlertDialog: parts },
      "state/atom": { useAtom: (a) => a.value },
      "state/phone": { phoneNow: () => false, usePhone: () => false }, "ui/Contracts": { Contracts: () => null }, "state/machines": NO_MACHINES, "lib/plane": { executionPlane: () => false },
      "state/paperRunActions": { deletePaper() {}, stopPaper() {} }, "lib/paperApi": { ...await namespace("lib/paperApi.ts"), startDefaults: () => new Promise(() => {}) },
      "state/paper": { startDialog: { value: null }, stopDialog: { value: clicked }, deleteDialog: { value: doomed }, useStartBlocks: () => () => null, useListingAt: () => null, useLifecycleBusy: () => locked, refusal: { get: () => null, set() {} },
        usePaperRuns: () => ({ runs: listed, running: 1, memory: null, starting: [] }),
        startPaper() {}, useStarting: () => false },
      "icons/Icon": { Icon: () => null },
    } });
    const { PaperDialogs } = await page("widgets/paper/PaperDialogs.tsx");
    return renderToStaticMarkup(createElement(PaperDialogs));
  }

  test("each open position with its side, size, entry and unrealised P&L, as the listing has it now", async () => {
    const now = run([position("P-1", "BTCUSDT", "-0.125", "97123.5", "96410.2", "89.16 USDT"),
      position("P-2", "ETHUSDT", "2", "3100", "3050", "-100 USDT")]);
    const html = await dialog(run([]), [now]);
    assert.match(html, /Stop paper\?/);
    assert.match(html, /BTCUSDT<\/span> <span class="text-pnl-down">Short<\/span> 0\.125/);
    assert.match(html, /@ 97,123\.5/);
    assert.match(html, /\+89\.16/);
    assert.match(html, /ETHUSDT<\/span> <span class="text-pnl-up">Long<\/span> 2/);
    assert.doesNotMatch(html, /Currently flat/, "the listing's positions, not the flat run the dialog opened on");
  });

  test("a flat run says so", async () => {
    const html = await dialog(run([position("P-1", "BTCUSDT", "0", "97123.5", "96410.2", "0 USDT")]), []);
    assert.match(html, /Currently flat/);
    assert.doesNotMatch(html, /BTCUSDT/);
  });

  test("a run whose state cannot be read is not said to be flat", async () => {
    const html = await dialog({ ...run([]), readings: { held: null } }, []);
    assert.match(html, /What it holds is unknown/);
    assert.doesNotMatch(html, /Currently flat/);
  });

  // "Delete run?" names only the copies that keep a deleted run: `paper delete` removes it from the Paper database,
  // whose Dolt history and backup keep it; the Paper database never reaches the research ledger or its public copy.
  test("deleting a sealed run names the Paper database, its history and backup, not the ledger or a public copy", async () => {
    const html = await dialog(null, [], { paper_id: 41, candidate: "rsi@3", state: "sealed" });
    const said = html.slice(html.indexOf("Delete run?")).replace(/\s+/g, " ");
    assert.match(said, /Paper database/);
    assert.match(said, /backup/);
    assert.doesNotMatch(said, /DoltHub|public|ledger/i);
  });

  test("Delete waits while another lifecycle operation holds the lock, and says which", async () => {
    const doomed = { paper_id: 41, candidate: "rsi@3", state: "sealed" };
    assert.doesNotMatch(await dialog(null, [], doomed), /<button[^>]*disabled=""[^>]*>(?:(?!<\/button>).)*Delete<\/button>/s);
    const html = await dialog(null, [], doomed, "Paper run 7 · carry@39 is stopping and sealing; Delete opens once it is sealed");
    assert.match(html, /<button[^>]*disabled=""[^>]*>(?:(?!<\/button>).)*Delete<\/button>/s);
    assert.match(html, /Paper run 7 · carry@39 is stopping and sealing; Delete opens once it is sealed\./);
  });
}
