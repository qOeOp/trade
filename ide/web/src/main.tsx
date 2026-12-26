import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Crashed } from "./ui/Crashed";
import { Waiting } from "./ui/Waiting";
import { readSetup, type Setup } from "./lib/setupApi";
import { SIGN_IN, signedOut } from "./lib/transport";
import { shared } from "./lib/shared";
import { followGraph } from "./graphFeed";
import { executionPlane, RESEARCH_ELSEWHERE } from "./lib/plane";
import { researchLines } from "./state/researchLines";
import type { DetailWidget, LineageWidget, View } from "./model/types";
import { firstRun } from "./state/firstRun";
import { detectLedger, openLinkedLedgerPage } from "./state/ledgerPages";
import { detectOverview } from "./state/market";
import { detectStatus } from "./state/about";
import { detectMarketImport } from "./state/marketImport";
import { detectLiveTrading, liveTrading } from "./state/liveTrading";
import { liveRunOf } from "./model/liveTrading";
import { detectPaperService, openLinked, paperRuns } from "./state/paper";
import { showLiveRun } from "./state/liveWorkspace";
import { showRunsPage } from "./state/shell";
import { phoneNow } from "./state/phone";
import { hasView, initSelection, isKnown, missing, selection } from "./state/selection";
import { chooseRun, choiceOf, choices as runChoices, restoreLiveRun, restoreStage } from "./state/stage";
import { readMachines } from "./state/machines";
import { ACTIVE, byAge } from "./model/chain";
import { viewStatus, type Choice } from "./state/update";
import "virtual:harmonyos-sans-sc.css";
import "./index.css";

const root = createRoot(document.getElementById("root")!);

let shown: View | null = null;

/** Draws `next`, keeping the selected version when it is still in it, and every part of the last view
 *  that did not change: a new ledger commit alone redraws nothing. Null drops it, and the next status shows instead. */
function show(next: View | null): void {
  if (next === null) {
    shown = null;
    return;
  }
  const view = shown = shared(shown, next);
  const lineage = view.widgets.find((w) => w.type === "lineage") as LineageWidget | undefined;
  const detail = view.widgets.find((w) => w.type === "candidate-detail") as DetailWidget | undefined;
  const prior = choiceOf(runChoices.get(), selection.get());
  // A stage or run the reader chose of the version shown instead of the linked one makes it their version.
  if (Object.keys(prior).length) missing.set(null);
  initSelection(new Set(lineage?.nodes.map((n) => n.id) ?? []), detail?.default ?? null);
  // A late research response must not replace the independently selected Live run.
  if (prior.stage === "live") {
    if (prior.liveRun) restoreLiveRun(prior.liveRun, liveTrading.get().view.runs.find((run) => run.id === prior.liveRun)?.candidate ?? null);
    else restoreStage("live");
  }
  root.render(<StrictMode><Crashed reset={view}><App view={view} /></Crashed></StrictMode>);
  if (!phoneNow()) openLinked();
}

// Before a view: what the shell's editor says instead of the graph.
const status = (text: string, busy = false, choices?: Choice[], next?: string[]) => {
  viewStatus.set({ text, busy, choices, next });
  if (shown === null) root.render(<StrictMode><Crashed reset={null}><App view={null} /></Crashed></StrictMode>);
};

const startFollowing = () => followGraph(show, status);

/** Whether a deployment's first start needs this page; if so it is shown, and the page follows the ledger once
 *  that start is done. A service that has not opened its port yet looks like one that has its ledger, so while no
 *  view has come the question is asked again. Only one line shows until the first answer, so that a new operator
 *  never sees the IDE's frame before its first start. */
async function begin(): Promise<void> {
  root.render(<StrictMode><Waiting text="Reading the ledger…" busy /></StrictMode>);
  let answer = await readSetup();
  const needed = () => typeof answer === "object" && answer.state !== "done";
  const ask = () => firstRun.set({ setup: answer as Setup, onReady: startFollowing });
  if (needed()) ask(); else startFollowing();
  status("Reading the ledger…", true);
  if (needed()) return;
  while (!needed() && answer === "down" && shown === null && !signedOut()) {
    await new Promise((resolve) => window.setTimeout(resolve, 3000));
    answer = await readSetup();
  }
  if (signedOut() && shown === null) status(SIGN_IN);
  if (needed() && shown === null) ask();
}

/** An execution-plane Web (the release host) draws no research graph and has no first start: the page opens on Runs,
 *  its versions are the line index's (the toolbar's Version, a phone's Run paper…), and the editor says where research
 *  is read instead. The address's version is selected once the index holds it; a desktop then opens the run the address
 *  names (a phone's Copy link), else, with no version named, the newest paper run still going (#4913). */
function serveExecution(): void {
  status(RESEARCH_ELSEWHERE);
  if (!phoneNow()) showRunsPage();
  const known = () => initSelection(new Set(researchLines.get().lines.flatMap((l) => l.candidates)), selection.get());
  let landed = phoneNow();
  const land = () => {
    const runs = paperRuns.get()?.runs ?? null;
    if (landed || !hasView() || runs === null) return;
    landed = true;
    if (openLinked() || selection.get() !== null) return;
    const going = runs.filter((r) => ACTIVE.has(r.state) && r.candidate !== null && isKnown(r.candidate)).sort((a, b) => byAge(b, a))[0];
    if (going) chooseRun(going);
  };
  researchLines.subscribe(() => { if (researchLines.get().loaded) known(); land(); });
  paperRuns.subscribe(land);
}

if (executionPlane()) serveExecution(); else { openLinkedLedgerPage(); void begin(); detectLedger(); }
void detectPaperService();
void readMachines();
void detectMarketImport();
detectStatus();
void detectOverview();
void detectLiveTrading();

// A link to a Live run (a Telegram message's, or a phone's Copy link for the desktop): the desktop opens it once
// Live lists it; a phone opens its own page (state/phone.ts). Only selection: nothing is sent to Live.
const linkedLive = new URLSearchParams(window.location.search).get("live");
if (linkedLive && !phoneNow()) {
  const stop = liveTrading.subscribe(() => {
    const run = liveRunOf(liveTrading.get().view.runs, linkedLive);
    if (!run) return;
    stop();
    showLiveRun(run.id);
  });
}
